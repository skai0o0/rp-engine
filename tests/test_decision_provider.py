from copy import deepcopy

import pytest

from rp_engine.decision_provider import (
    DecisionRequest,
    DecisionResponse,
    validate_decision_response,
)

_CHOICES = [
    {"id": "wait", "label": "Chờ"},
    {"id": "help", "label": "Đề nghị giúp"},
    {"id": "carry", "label": "Mang tài liệu"},
]
_LEVELS = [
    {"id": "calm", "label": "Bình tĩnh"},
    {"id": "uneasy", "label": "Khó chịu"},
    {"id": "upset", "label": "Bực rõ"},
]


def _comparison_request(state, *, options=None, revision=0):
    return DecisionRequest.model_validate(
        {
            "actor_id": "bella",
            "revision": revision,
            "state": state,
            "questions": [
                {"question_id": "will_help", "kind": "noul", "prompt": "Bella muốn giúp không?"},
                {
                    "question_id": "next",
                    "kind": "choice",
                    "prompt": "Bella làm gì tiếp?",
                    "options": _CHOICES if options is None else options,
                },
                {
                    "question_id": "anger",
                    "kind": "score",
                    "prompt": "Bella đang bực đến mức nào?",
                    "levels": _LEVELS,
                },
            ],
        }
    )


def _recorded_fixture(probability_yes, choices, levels):
    return {
        "provider": "contract_fixture",
        "answers": {
            "will_help": {"kind": "noul", "probability_yes": probability_yes},
            "next": {
                "kind": "choice",
                "probabilities": choices,
                "selected_id": max(choices, key=choices.get),
            },
            "anger": {"kind": "score", "probabilities": levels},
        },
    }


def _validated_fixture(request, raw):
    response = DecisionResponse.model_validate_json(
        DecisionResponse.model_validate(raw).model_dump_json()
    )
    validate_decision_response(request, response)
    return response


@pytest.mark.parametrize(
    ("field", "changed_value", "probability_yes", "options", "top"),
    [
        ("goal", "Đã có người mang tài liệu", 0.2, (0.7, 0.2, 0.1), "wait"),
        ("personality", "Dè dặt khi tự đề nghị", 0.4, (0.5, 0.3, 0.2), "wait"),
        ("utterance", "Tài liệu chưa được mang vào phòng đâu", 0.8, (0.1, 0.2, 0.7), "carry"),
        ("wall_color", "Xanh lam", 0.8, (0.1, 0.2, 0.7), "carry"),
    ],
    ids=["state", "personality", "vietnamese-paraphrase", "irrelevant-context"],
)
def test_decision_comparison_fixture_preserves_paired_outputs(
    field, changed_value, probability_yes, options, top
):
    """Use predeclared comparison labels to exercise the contract without model inference."""
    state = {
        "goal": "Còn cần người mang tài liệu",
        "personality": "Chủ động giúp khi có thể",
        "utterance": "Chưa ai đem tài liệu vô phòng cả",
        "wall_color": "Trắng",
    }
    comparison = {**state, field: changed_value}
    assert {key for key in state if state[key] != comparison[key]} == {field}
    ordinal = {"calm": 0.8, "uneasy": 0.15, "upset": 0.05}
    base = _validated_fixture(
        _comparison_request(state),
        _recorded_fixture(0.8, {"wait": 0.1, "help": 0.2, "carry": 0.7}, ordinal),
    )
    changed = _validated_fixture(
        _comparison_request(comparison),
        _recorded_fixture(probability_yes, dict(zip(("wait", "help", "carry"), options)), ordinal),
    )
    assert changed.answers["will_help"].probability_yes == probability_yes
    assert changed.answers["next"].selected_id == top
    assert (changed.answers["will_help"] == base.answers["will_help"]) == (top == "carry")
    assert (changed.answers["next"] == base.answers["next"]) == (top == "carry")


def test_decision_choice_permutation_keys_results_by_option_id():
    state = {"goal": "Mang tài liệu vào phòng"}
    raw = _recorded_fixture(
        0.8,
        {"wait": 0.1, "help": 0.2, "carry": 0.7},
        {"calm": 0.8, "uneasy": 0.15, "upset": 0.05},
    )
    base = _comparison_request(state)
    reversed_request = _comparison_request(state, options=list(reversed(_CHOICES)))
    assert base.questions[1].options[0].id == "wait"
    assert reversed_request.questions[1].options[0].id == "carry"
    assert _validated_fixture(base, raw) == _validated_fixture(reversed_request, raw)

    invalid = deepcopy(raw)
    invalid["answers"]["next"]["probabilities"]["unavailable"] = invalid["answers"]["next"][
        "probabilities"
    ].pop("wait")
    with pytest.raises(ValueError, match="decision_answer_support"):
        _validated_fixture(reversed_request, invalid)


def test_decision_score_fixture_preserves_ordinal_distributions():
    examples = [
        ("Bella thở đều và tiếp tục công việc", {"calm": 0.8, "uneasy": 0.2, "upset": 0.0}, "calm"),
        ("Bella cau mày rồi hạ giọng", {"calm": 0.1, "uneasy": 0.8, "upset": 0.1}, "uneasy"),
        (
            "Bella gằn giọng vì đã nhắc việc này ba lần",
            {"calm": 0.0, "uneasy": 0.2, "upset": 0.8},
            "upset",
        ),
    ]
    scores = []
    for text, distribution, mode in examples:
        result = _validated_fixture(
            _comparison_request({"observation": text}),
            _recorded_fixture(0.5, {"wait": 0.5, "help": 0.25, "carry": 0.25}, distribution),
        )
        probabilities = result.answers["anger"].probabilities
        assert probabilities == distribution
        assert max(probabilities, key=probabilities.get) == mode
        scores.append(
            sum(index * probabilities[level["id"]] for index, level in enumerate(_LEVELS))
        )
    assert scores[0] < scores[1] < scores[2]
