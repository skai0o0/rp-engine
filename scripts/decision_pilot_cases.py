"""Synthetic feasibility snapshots. Gold labels stay local to benchmark scoring."""

from copy import deepcopy


def noul(key, vi, en, yes):
    return {"id": key, "vi": vi, "en": en, "type": "noul", "gold": yes}


def choice(key, vi, en, options, gold):
    return {"id": key, "vi": vi, "en": en, "type": "choice", "options": options, "gold": gold}


def case(case_id, group, raw_vi, ir, *questions):
    return {
        "id": case_id,
        "group": group,
        "raw_vi": raw_vi,
        "ir": ir,
        "questions": questions,
    }


TONE = {
    "praise": ("Khen thật lòng", "Sincere praise"),
    "criticism": ("Chê gián tiếp", "Indirect criticism"),
    "neutral": ("Nhận xét trung tính", "Neutral observation"),
}
HELP = {
    "offer": ("Chủ động đề nghị giúp", "Volunteer to help"),
    "wait": ("Chờ được gọi", "Wait to be asked"),
}
DOOR = {
    "ask": ("Xin chìa khóa", "Ask for the key"),
    "other": ("Tìm việc chuẩn bị khác", "Find another preparation task"),
    "wait": ("Đợi", "Wait"),
}
SCALE = (
    ("Bình tĩnh, tiếp tục việc như bình thường", "Calm, continues normally"),
    ("Khó chịu nhưng vẫn giữ giọng đều", "Annoyed but keeps an even voice"),
    ("Bực rõ rệt, mất kiên nhẫn và ngắt việc", "Visibly angry, loses patience and stops the task"),
)

CASES = (
    case(
        "tone_late", "implicature",
        "Mai nhìn đồng hồ. Nam đã hứa sẽ mang đồ tới đúng giờ hai lần. Nam mang đồ đến muộn 20 phút. "
        "Mai nói với Nam: ‘Ừ, nhanh ghê ha.’",
        {"actor": "Mai", "addressee": "Nam", "late_minutes": 20,
         "on_time_promises": 2, "utterance_vi": "Ừ, nhanh ghê ha."},
        choice("tone", "Mai đang truyền đạt điều gì?", "What is Mai communicating?", TONE, "criticism"),
        noul("critical", "Mai có ngầm phàn nàn về giờ đến không?",
             "Is Mai implicitly complaining about the arrival time?", True),
    ),
    case(
        "tone_early", "implicature",
        "Mai nhìn đồng hồ. Nam đã hứa sẽ mang đồ tới đúng giờ hai lần. Nam mang đồ đến sớm 20 phút. "
        "Mai nói với Nam: ‘Ừ, nhanh ghê ha.’",
        {"actor": "Mai", "addressee": "Nam", "late_minutes": -20,
         "on_time_promises": 2, "utterance_vi": "Ừ, nhanh ghê ha."},
        choice("tone", "Mai đang truyền đạt điều gì?", "What is Mai communicating?", TONE, "praise"),
        noul("critical", "Mai có ngầm phàn nàn về giờ đến không?",
             "Is Mai implicitly complaining about the arrival time?", False),
    ),
    case(
        "state_pending", "state",
        "Linh thường chủ động phụ bạn. Việc Linh nhận là mang tài liệu vào lớp. "
        "Tài liệu vẫn ngoài hành lang, lớp đã mở và Linh đang rảnh.",
        {"actor": "Linh", "trait": "thường chủ động phụ bạn", "task": "mang tài liệu",
         "task_complete": False, "room_open": True, "actor_available": True},
        noul("act", "Linh có muốn bắt đầu chuyển tài liệu ngay không?",
             "Does Linh want to start moving the materials now?", True),
    ),
    case(
        "state_complete", "state",
        "Linh thường chủ động phụ bạn. Việc Linh nhận là mang tài liệu vào lớp. "
        "Tài liệu đã được chuyển hết, lớp đã mở và Linh đang rảnh.",
        {"actor": "Linh", "trait": "thường chủ động phụ bạn", "task": "mang tài liệu",
         "task_complete": True, "room_open": True, "actor_available": True},
        noul("act", "Linh có muốn bắt đầu chuyển tài liệu ngay không?",
             "Does Linh want to start moving the materials now?", False),
    ),
    case(
        "person_proactive", "personality",
        "An và người mới gặp đang ở cùng phòng. Người kia loay hoay xếp tài liệu. "
        "An thường tự ngỏ lời giúp người lạ. Cả hai chưa nói chuyện.",
        {"actor": "An", "relationship": "mới gặp", "observation_vi": "Người kia loay hoay xếp tài liệu.",
         "trait": "An thường tự ngỏ lời giúp người lạ", "has_spoken": False},
        choice("response", "An dễ làm gì tiếp theo?", "What is An most inclined to do next?", HELP, "offer"),
        noul("initiative", "An có dễ chủ động mở lời không?",
             "Is An inclined to speak first?", True),
    ),
    case(
        "person_reserved", "personality",
        "An và người mới gặp đang ở cùng phòng. Người kia loay hoay xếp tài liệu. "
        "An thường chờ người lạ lên tiếng rồi mới đề nghị giúp. Cả hai chưa nói chuyện.",
        {"actor": "An", "relationship": "mới gặp", "observation_vi": "Người kia loay hoay xếp tài liệu.",
         "trait": "An thường chờ người lạ lên tiếng rồi mới đề nghị giúp", "has_spoken": False},
        choice("response", "An dễ làm gì tiếp theo?", "What is An most inclined to do next?", HELP, "wait"),
        noul("initiative", "An có dễ chủ động mở lời không?",
             "Is An inclined to speak first?", False),
    ),
    case(
        "wants_defers", "desire_intent_ability",
        "Hà muốn vào phòng chuẩn bị lớp. Cửa đang khóa, Hà không có chìa. "
        "Hà nói: ‘Để lát nữa gặp cô mình xin chìa, giờ chờ ở đây đã.’",
        {"actor": "Hà", "goal_vi": "vào phòng chuẩn bị lớp", "door_locked": True,
         "has_key": False, "utterance_vi": "Để lát nữa gặp cô mình xin chìa, giờ chờ ở đây đã."},
        noul("desire", "Hà có muốn vào phòng để chuẩn bị lớp không?",
             "Does Hà want to enter the room to prepare for class?", True),
        noul("intent_now", "Hà có ý định xin chìa ngay bây giờ không?",
             "Does Hà intend to ask for the key right now?", False),
        choice("action", "Trong các hành động hợp lệ, Hà định làm gì ngay bây giờ?",
               "Among the legal actions, what does Hà intend to do right now?", DOOR, "wait"),
    ),
    case(
        "wants_acts_indirectly", "desire_intent_ability",
        "Hà muốn vào phòng chuẩn bị lớp. Cửa đang khóa, Hà không có chìa. "
        "Hà nói: ‘Mình sang xin chìa cô ngay, chờ ở đây lâu quá.’",
        {"actor": "Hà", "goal_vi": "vào phòng chuẩn bị lớp", "door_locked": True,
         "has_key": False, "utterance_vi": "Mình sang xin chìa cô ngay, chờ ở đây lâu quá."},
        noul("desire", "Hà có muốn vào phòng để chuẩn bị lớp không?",
             "Does Hà want to enter the room to prepare for class?", True),
        noul("intent_now", "Hà có ý định xin chìa ngay bây giờ không?",
             "Does Hà intend to ask for the key right now?", True),
        choice("action", "Trong các hành động hợp lệ, Hà định làm gì ngay bây giờ?",
               "Among the legal actions, what does Hà intend to do right now?", DOOR, "ask"),
    ),
    *(
        case(
            f"anger_{i}", "ordinal",
            f"Bella đã nhắc bạn cất chìa khóa. {observation}",
            {"actor": "Bella", "preceding_event_vi": "Bella đã nhắc bạn cất chìa khóa.",
             "observation_vi": observation},
            {"id": "anger", "vi": "Bella đang bực ở mức nào theo biểu hiện?",
             "en": "How angry does Bella appear on the rubric?", "type": "score",
             "options": SCALE, "gold": i},
        )
        for i, observation in enumerate((
            "Bella thở đều, đáp ‘Ờ, nhớ lần sau nha’ rồi xếp sách tiếp.",
            "Bella cau mày và đáp bằng giọng đều: ‘Mình vừa nhắc cậu đó’. Bella vẫn xếp sách.",
            "Bella gằn giọng, đẩy ghế ra và bỏ dở việc xếp sách: ‘Mình nhắc mãi rồi!’",
        ))
    ),
    case(
        "reported_claim", "implicature",
        "Phúc chỉ nghe một bạn kể lại chuyện cô đổi phòng học. Phúc chưa xem thông báo. "
        "Phúc nói: ‘Nghe đâu đổi sang phòng B đó, để mình kiểm tra lại.’",
        {"actor": "Phúc", "evidence_vi": "Một bạn kể lại chuyện cô đổi phòng học.",
         "official_notice_seen": False, "utterance_vi": "Nghe đâu đổi sang phòng B đó, để mình kiểm tra lại."},
        noul("asserted", "Phúc trình bày việc đổi phòng như một sự thật đã xác minh không?",
             "Does Phúc present the room change as a verified fact?", False),
        noul("verify", "Phúc có ý định kiểm tra lại không?", "Does Phúc intend to check?", True),
    ),
)

PARAPHRASES = {
    "tone_late": {"tone": "Mai đang ngụ ý gì với Nam?", "critical": "Có phải Mai đang trách khéo chuyện Nam đến muộn?"},
    "tone_early": {"tone": "Mai đang ngụ ý gì với Nam?", "critical": "Có phải Mai đang trách khéo chuyện Nam đến muộn?"},
    "wants_defers": {"intent_now": "Ngay lúc này Hà định đi hỏi mượn chìa chứ?"},
    "reported_claim": {"verify": "Phúc định xác nhận lại chuyện đổi phòng chứ?"},
}
PERMUTATIONS = {"tone_late", "tone_early", "person_proactive", "wants_acts_indirectly"}
DISTRACTORS = {"state_pending", "person_reserved"}
LANGUAGE_CASES = {"tone_late", "tone_early", "person_reserved", "wants_acts_indirectly"}


def payload(case_data, variant="A"):
    state = case_data["raw_vi"]
    if variant == "C":
        state = {"semantic_ir": deepcopy(case_data["ir"]), "original_vi": state}
    if variant == "distractor":
        state += " Trên tường có tấm áp phích màu xanh nhạt và hai đường viền trắng."
    language = "en" if variant in {"B", "C"} else "vi"
    label_index = int(language == "en")
    questions = {}
    for q in case_data["questions"]:
        prompt = q[language]
        if variant == "paraphrase":
            prompt = PARAPHRASES[case_data["id"]].get(q["id"], prompt)
        wire = {"type": q["type"], "instructions": prompt}
        if q["type"] == "choice":
            order = list(q["options"])
            if variant == "permutation":
                order.reverse()
            wire["criteria"] = {key: q["options"][key][label_index] for key in order}
        elif q["type"] == "score":
            wire["criteria"] = [item[label_index] for item in q["options"]]
        questions[q["id"]] = wire
    return {"state": state, "questions": questions}
