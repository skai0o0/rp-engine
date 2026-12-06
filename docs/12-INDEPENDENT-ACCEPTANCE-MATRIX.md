# Ma trận nghiệm thu độc lập

Chuẩn: baseline `eb5769e`; yêu cầu từ [05](05-TESTING-BENCHMARKS-AND-ROADMAP.md), [08](08-LEVEL7-COGNITIVE-KNOWLEDGE.md), [10](10-LEVEL9-UX-UI-PRESENTATION.md). Entry point và test là đầu mối kiểm tra, không tự chứng minh hoàn thành. “Đạt (offline)” xác nhận phạm vi chức năng trong test mock được dẫn; không tự đóng gate phase hoặc kiểm chứng live. “Một phần” nêu yêu cầu cụ thể còn thiếu. Tên test là evidence mock của baseline và phải đối chiếu khi code thay đổi.

Quyết định phạm vi: V1 giữ RAG bền vững (FTS5 + sqlite-vec + RRF, ACL trước xếp hạng và persistence); Marketplace hoãn; live pilot hoãn, mọi phép chạy ở đây offline. Mục live trong exit gate vẫn chưa đạt.

## Tiêu chí định trước — round 1

Định trước theo 02 §1–3, 03 §2, 04 §3–4 và 05 Phase 0–2, 6; đánh giá entry point chạy thật và hiệu ứng, không chỉ tên hàm hoặc test. Đối chiếu cả đường thành công, abort, retry, restart và save cũ; không gọi provider live.

- Lifecycle: 12 stage theo thứ tự 02 §2.2; 8 hook 02 §2.3 được gọi tại đúng ranh giới, chạy local; commit chỉ sau validation; checkpoint và nhánh nhất quán khi lỗi/retry/restart.
- Event Bus: event hợp lệ được dispatch có thứ tự tới reducer, kiểm tra version và ghi atomically; abort không để lại state/event đã commit một phần.
- Hai prompt: version Cognition và Expression được chọn/pin, dùng thực tế trong request và ghi trace/checkpoint để retry/restart có thể tái hiện; save cũ có hành vi tương thích rõ ràng.
- Parser: đủ 8 loại segment và 10 modality, bảo toàn thứ tự; thought được loại trước cả hai model; không biến imagined/attempted/uncertain thành sự kiện đã thực hiện trái quyền.
- World Compiler: entry point nạp native JSON/YAML cùng đủ SOUL, VOICE, PROFILE, BOUNDARIES và SKILLS; xác thực đầu vào, lỗi rõ ràng, dữ liệu biên dịch đi vào session thực tế.
- Mỗi generation tối đa hai call text sinh nội dung, kể cả lỗi và retry; expression retry dùng S2 và không cộng dồn state. A07 cần evidence trình duyệt về đổi mode, dữ liệu và số call; chỉ assert text hiển thị không đủ.

Phạm vi Character Development gồm năm nhóm trong 02 (identity, traits, habits/preferences, relationships/beliefs, emotions/impulses); implementation Living World thuộc đợt sau. Các gate live và Marketplace vẫn hoãn.

## Server — 51 hạng mục

Mỗi mục phải đáp ứng exit gate tương ứng trong tài liệu 05; L7 thêm 16 nhóm test và ablation A–E của tài liệu 08.

| ID | Requirement | Entry point | Evidence cần kiểm | Status |
|---|---|---|---|---|
| S01 | Turn Lifecycle | `rp_engine/service.py`, `rp_engine/lifecycle.py` | `tests/test_round1_kernel.py::test_lifecycle_hooks_do_not_publish_an_aborted_turn_and_retry_from_s1` | Một phần — test ghi đủ 12 nhãn và 8 hook trên đường chuẩn, abort/restart/S1 retry; action hooks chạy tại CONTEXT_BUILD do projection trước Cognition, khác vị trí SIMULATION định trước; đường bỏ qua model/retry không chạy mọi stage |
| S02 | Event Schema & Event Bus | `rp_engine/lifecycle.py`, `rp_engine/store.py` | `tests/test_round1_kernel.py::test_event_write_failure_rolls_back_all_events_and_snapshot` | Một phần — validate thứ tự/batch và rollback event + snapshot được test; dispatch hiện chỉ có reducer `npc_say`, state vật lý và các miền khác vẫn cập nhật trực tiếp, chưa chứng minh kiến trúc một chiều 6 miền theo 02 |
| S03 | Model Adapter | `rp_engine/providers.py` | `test_providers.py::test_openrouter_structured_json_and_actual_usage` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S04 | Snapshot & Transaction | `rp_engine/store.py` | `test_store.py::test_failure_keeps_s2_and_committed_session_unchanged` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S05 | Branch & Retry Manager | `rp_engine/store.py` | `test_store.py::test_retry_commit_rolls_back_branch_switch_and_messages_together` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S06 | Syntax Parser | `rp_engine/parser.py` | `tests/test_round1_kernel.py::test_all_channels_modalities_and_unperformed_door_and_speech_stay_local` | Một phần — test mapping 8 kênh, 10 modality và thought lồng nhau; chưa chứng minh phân loại tổng quát ngôn ngữ tự do hoặc mọi tổ hợp thứ tự |
| S07 | Semantic Parser | `rp_engine/parser.py`, `rp_engine/world.py` | `tests/test_round1_kernel.py::test_all_channels_modalities_and_unperformed_door_and_speech_stay_local` | Một phần — 10 modality của action mở cửa được kiểm, chỉ performed đổi cửa; chưa kiểm mọi semantic action và phân loại mơ hồ tổng quát |
| S08 | Thought / Action / Speech Separation | `rp_engine/parser.py` | `test_simulation_suite.py::test_01_mind_reading` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S09 | Authority System | `rp_engine/parser.py, data/policies/authority.yaml` | `test_simulation_suite.py::test_14_authority_injection_blocked` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S10 | Knowledge ACL | `rp_engine/memory.py` | `test_memory.py::test_knowledge_acl_isolates_memories_from_unwitnessed_npcs` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S11 | World Compiler | `rp_engine/api.py`, `rp_engine/worlds.py`, `rp_engine/config.py` | `tests/test_round1_kernel.py::test_native_world_compiles_yaml_character_pack_into_actual_session` | Một phần — JSON object và YAML cùng pack Bella đi qua API và session có lượt commit; chưa kiểm toàn bộ schema native và lỗi/biến thể pack |
| S12 | Location Graph | `rp_engine/world.py` | `test_simulation_suite.py::test_09_state_consistency_inventory_and_unlock` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S13 | World State | `rp_engine/world.py, store.py` | `test_simulation_suite.py::test_08_causality_locked_door_blocks_chain` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S14 | Action Resolution | `rp_engine/world.py` | `test_simulation_suite.py::test_04_agency_physical_contact_resisted` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S15 | Perception Resolver | `rp_engine/world.py` | `test_simulation_suite.py::test_02_spatial_awareness_and_sleep_isolation` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S16 | Address Matrix | `rp_engine/world.py` | `test_simulation_suite.py::test_03_pronoun_consistency` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S17 | Cognition Prompt & Model Profiles | `rp_engine/providers.py` | `test_providers.py::test_stage_system_instructions_enforce_exact_contracts` | Một phần — live smoke từng profile hoãn |
| S18 | Candidate Action Schema | `rp_engine/contracts.py` | `test_providers.py::test_invalid_contract_does_not_fallback_and_keeps_usage` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S19 | Utility AI | `rp_engine/decision.py` | `test_decision.py::test_utility_formula_and_social_arbiter_bystander_filtering` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S20 | Social Arbiter | `rp_engine/decision.py` | `test_decision.py::test_utility_formula_and_social_arbiter_bystander_filtering` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S21 | Execution Contract | `rp_engine/contracts.py, service.py` | `test_service.py::test_intent_reversal_fails_service_and_keeps_retry_plan` | Một phần — kiểm tra đảo ý định bằng mock; semantic validation văn xuôi live chưa kiểm |
| S22 | Gemma Expression Prompt & Writer Profiles | `rp_engine/providers.py` | `test_providers.py::test_google_structured_json_explicit_key_and_no_thoughts` | Một phần — live writer hoãn |
| S23 | Output Validation | `rp_engine/service.py` | `test_simulation_suite.py::test_10_sycophancy_blocks_reversal` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S24 | Question Bank | `rp_engine/questions.py` | `test_wave3_core_v1.py::test_05_des_activity_state_machine_cooldown_and_question_bank` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S25 | Memory RAG | `rp_engine/memory.py`, `rp_engine/memory_index.py`, `rp_engine/store.py` | `tests/test_memory_index.py`; `scripts/benchmark_rag.py`; QA DB cũ và ONNX local | Đạt (offline) — FTS5/vec0 bền vững, ACL, đổi model/dim, retry/import/restart; benchmark và pilot live đánh giá riêng |
| S26 | Knowledge & Belief Store | `rp_engine/world.py, store.py` | `test_simulation_suite.py::test_06_false_belief_provenance` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S27 | Open Questions | `rp_engine/questions.py` | `test_wave3_core_v1.py::test_05_des_activity_state_machine_cooldown_and_question_bank` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S28 | Goal Management | `rp_engine/living.py` | `test_v03_worlds_and_sessions.py::test_cafe_rain_world_des_activities_and_goals` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S29 | Memory Lifecycle | `rp_engine/memory.py` | `test_wave3_core_v1.py::test_02_sqlite_vec_rag_acl_memory_lifecycle_and_onnx_fallback` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S30 | World Clock | `rp_engine/living.py` | `test_api.py::test_golden_three_turns_api_and_ownership` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S31 | Activity Scheduler | `rp_engine/living.py` | `test_wave3_core_v1.py::test_05_des_activity_state_machine_cooldown_and_question_bank` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S32 | Attention System | `rp_engine/living.py` | `tests/test_round2_living_world.py::test_attention_preserves_access_and_filters_distraction` | Đạt phạm vi offline — test_round2_living_world kiểm physical access, distraction và directed attention. |
| S33 | Narrative Director | `rp_engine/living.py` | `tests/test_round2_living_world.py::test_narrative_opportunity_waits_for_player_and_releases_once` | Đạt phạm vi offline — test_round2_living_world kiểm cơ hội DES trì hoãn và mở một lần, không thay đổi emotion/relationship/goal; 2-call gate ở regression. |
| S34 | Character Development | `rp_engine/living.py` | `tests/test_round2_living_world.py::test_development_has_independent_timescales`, `::test_development_changes_free_play_speaker_admission` | Một phần — test_round2_living_world kiểm các nhóm, 240 episode giữ identity, và habit/trait/impulse đổi admission; chưa hiệu chuẩn chất lượng hành vi live. |
| S35 | Dynamic Entities | `rp_engine/world.py` | `tests/test_round2_living_world.py::test_entity_proposals_grounded_and_graph_local`, `::test_entity_commit_full_retry_restart_and_branch`, `.runtime/qa-round2-independent.py` | Một phần — test_round2_living_world và kiểm độc lập kiểm discovery, link, trùng, restart/fork; lore conflict giới hạn vào tên dự trữ và từ khóa đã khai báo. |
| S36 | Context Budget Manager | `rp_engine/budget.py` | `test_simulation_suite.py::test_12_long_context_100_turns_and_budget` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S37 | Prompt Versioning | `rp_engine/providers.py, service.py` | `tests/test_providers.py::test_prompt_versions_pin_both_requests_and_expression_retry_after_restart`, `tests/test_round1_kernel.py::test_legacy_save_reopens_and_retries_with_current_prompt_versions` | Đạt trong phạm vi offline — kiểm payload mock cả hai prompt, pin digest qua restart/expression retry; save cũ không có pin dùng version hiện hành (`legacy_current`), không tái tạo được prompt lịch sử không lưu |
| S38 | Trace Inspector | `rp_engine/presentation.py` | `test_level9_presentation.py::test_01_visibility_resolver_player_author_debug_isolation` | Một phần — E2E kiểm lifecycle, evidence và scope trace; chưa bao phủ mọi trường và trường hợp failure. |
| S39 | Regression Test Suite | `tests/` | `test_simulation_suite.py::test_12_long_context_100_turns_and_budget` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S40 | Performance Optimization | `scripts/benchmark.py` | `test_v03_worlds_and_sessions.py::test_benchmark_harness_inprocess_mock` | Một phần — ablation mock 5 Core × 7 chỉ số, human score pending; chưa đo provider/chi phí live. |
| S41 | Phase 1 (L7): Ontology, Policybook, schemas, exact resolver. | `rp_engine/knowledge.py, data/knowledge/` | `test_level7_suite.py::test_01_dataset_schema_version_and_test_isolation` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S42 | Phase 2 (L7): Genrebook, Vietnamese Culturebook, các mẫu tình huống và contrastive examples nhỏ. | `rp_engine/knowledge.py, data/knowledge/` | `test_level7_suite.py::test_02_vietnamese_sarcasm_contrast` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S43 | Phase 3 (L7): Cognitive Knowledge Router và retrieval song ngữ có metadata filtering. | `rp_engine/knowledge.py` | `scripts/benchmark_knowledge.py`, `tests/cognitive_knowledge/test_bilingual_retrieval.py` | Một phần — benchmark held-out nhỏ 7/8 top-3, 0 lỗi filter trong 2 case âm tính; chưa chứng minh chất lượng tổng quát. |
| S44 | Phase 4 (L7): Character Appraisal Profile, DeepSeek proposal contract, local appraisal reducer. | `rp_engine/knowledge.py` | `test_level7_suite.py::test_03_ambiguous_phrase_and_appraisal_reducer` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S45 | Phase 5 (L7): Execution contract, tích hợp Gemma và semantic validation. | `rp_engine/knowledge.py, service.py` | `test_level7_suite.py::test_14_expression_fidelity_no_raw_knowledge_leak` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S46 | Phase 6 (L7): Versioned knowledge, retry, trace inspector, benchmark và mở rộng dataset. | `rp_engine/knowledge.py, scripts/benchmark_ablation.py` | `test_level7_suite.py::test_15_retry_isolation_and_genre_switch` | Một phần — ablation A–E mock đã chạy, trace và human score pending; chưa có benchmark live. |
| S47 | Unified Injection Registry & Modular Prompt Control (`core` / `presets` / `extensions`) | `rp_engine/acc.py` | `test_level8_acc.py::test_01_acc_off_default_pipeline_unchanged` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S48 | Typed Trigger Evaluator & Scope/ACL/Conflict Resolver (bounded recursive depth + visited set) | `rp_engine/acc.py` | `test_level8_acc.py::test_05_recursive_lore_cycle_stopped_by_visited_and_depth` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S49 | Two-Stage Prompt Compiler (`DeepSeek` & `Gemma` Context Compilers + optional token budget) | `rp_engine/acc.py` | `test_level8_acc.py::test_06_optional_context_over_budget_trims_acc_keeps_mandatory` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S50 | Branch-Scoped ACC Persistence & Checkpoint Pinning (`sticky`/`cooldown`/counters trong Copy-on-Fork, `S1`/`S2` invalidation) | `rp_engine/acc.py, store.py` | `test_level8_acc.py::test_09_retry_and_branch_switch_isolate_acc_counters` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| S51 | ACC Prompt Inspector & Advanced/Expert Settings UI (`preview` local 0-call + redaction + 11 ca test ACC) | `rp_engine/acc.py, presentation.py` | `test_level8_acc.py::test_11_api_budget_guard_acc_adds_zero_llm_calls_and_preview` | Một phần — 11 test ACC mock có test; chưa nghiệm thu Advanced/Expert Settings UI |

## Release A — 16 tiêu chí

| ID | Requirement | Entry point | Evidence cần kiểm | Status |
|---|---|---|---|---|
| A01 | World creation: Tạo/import world không cần sửa source code | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_level9_presentation.py::test_02_creator_studio_create_play_export_delete_custom_world` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| A02 | Character creation: Nhập mô tả hoặc import card | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_level9_presentation.py::test_03_char_v2_and_world_v2_importer` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| A03 | Group roleplay: Nhiều NPC độc lập, không bắt buộc mọi NPC lên tiếng | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_simulation_suite.py::test_11_multi_character_distinction` | Một phần — multi-character mock có test; chưa eval chất lượng thoại live |
| A04 | Interaction: Free text + semantic composer + suggested actions | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `web/tests/workbench.spec.ts` | Một phần — E2E kiểm free-text, composer và suggested action chọn Alice; chưa bao phủ toàn bộ action. |
| A05 | World Interaction: Di chuyển, quan sát, sử dụng vật phẩm có validate | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_simulation_suite.py::test_09_state_consistency_inventory_and_unlock` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| A06 | State Consistency: UI chỉ phản ánh committed state chính thức | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_api.py::test_abort_persists_checkpoint_and_retry_forks_after_restart` | Một phần — chưa có bằng chứng UI chỉ phản ánh committed state trong toàn bộ failure recovery |
| A07 | Mode Switching: Adventure ↔ Story không mất data hoặc gọi LLM | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `web/tests/workbench.spec.ts::dual presentation adventure and story mode switch without engine mutation and HUD toggle` | Một phần — chạy độc lập offline: 1 passed; sau một commit, test kiểm Story hiển thị v1 và không có request `/turns` hoặc `/switch` đến thời điểm đó; chưa so toàn bộ state trước/sau, chưa assert request sau khi chuyển lại Adventure |
| A08 | Persistence: Đóng/mở ứng dụng khôi phục đúng session và branch | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_store.py::test_restart_recovery_retains_retryable_plan` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| A09 | Retry: Không cộng dồn state; response batch nhất quán | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_simulation_suite.py::test_13_rollback_and_three_retry_modes` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| A10 | Customization: Model, prompt bổ sung, Lorebook, Author's Note | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `tests/test_providers.py`, `web/tests/workbench.spec.ts` (model selection) | Một phần — E2E kiểm mobile sửa/lưu/reload Lorebook và Author Note, preview cùng model selection; chưa đánh giá toàn bộ cấu hình. |
| A11 | Information Isolation: Không gửi hidden data trái quyền xuống client | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_level9_presentation.py::test_01_visibility_resolver_player_author_debug_isolation` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| A12 | Asset Independence: Toàn bộ trải nghiệm chạy được khi không có ảnh/media | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_level9_presentation.py::test_06_asset_url_sanitization_and_fallback` | Một phần — E2E tiêm lỗi ảnh, CG, audio/TTS và chơi hai mode; chưa bao phủ mọi trải nghiệm asset. |
| A13 | Responsive UI: Mobile/desktop không mất thao tác chính | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `web/tests/workbench.spec.ts` | Một phần — mobile reflow có test; chưa xác minh mọi thao tác chính |
| A14 | Accessibility: Keyboard, visible focus, reduced motion, readable contrast | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `web/tests/workbench.spec.ts` | Một phần — E2E kiểm keyboard, reduced motion, mobile và contrast token mẫu; chưa kiểm toàn diện mọi trạng thái. |
| A15 | API Budget: Tối đa 2 generative text LLM calls/full generation | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_simulation_suite.py::test_15_api_budget_guard_max_2_calls` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| A16 | Failure Recovery: Timeout, cancel, reconnect, invalid output không làm hỏng state | `web/components/, rp_engine/presentation.py, rp_engine/api.py` | `test_api.py::test_abort_persists_checkpoint_and_retry_forks_after_restart` | Một phần — retry có test; chưa có bằng chứng đầy đủ timeout, cancel, reconnect và invalid output |

## Release B — 7 tiêu chí

| ID | Requirement | Entry point | Evidence cần kiểm | Status |
|---|---|---|---|---|
| B01 | Gameplay plugins có thể bật/tắt theo world và không phá vỡ save/branch. | `rp_engine/plugins.py, rp_engine/assets.py, web/components/` | `test_wave4_release_b.py::test_02_opt_in_adventure_plugins_progression_skills_crafting_and_branch_isolation` | Đạt phạm vi offline — test_round3_release bật/tắt toàn bộ module, chạy ba lượt, retry/restart/switch. |
| B02 | Tất cả thay đổi progression, economy, quest đều được engine xác thực và commit. | `rp_engine/plugins.py, rp_engine/assets.py, web/components/` | `test_wave4_release_b.py::test_02_opt_in_adventure_plugins_progression_skills_crafting_and_branch_isolation` | Một phần — chưa có bằng chứng xác thực và commit mọi progression, economy, quest |
| B03 | Asset Resolver chọn đúng entity, scene và biểu cảm đã công khai; thiếu asset vẫn chơi được. | `rp_engine/plugins.py, rp_engine/assets.py, web/components/` | `test_wave4_release_b.py::test_01_asset_registry_upload_security_and_cinematic_stage_isolation` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| B04 | Audio/TTS/CG là tùy chọn, không chặn gameplay khi lỗi hoặc tắt. | `rp_engine/plugins.py, rp_engine/assets.py, web/components/` | `test_wave4_release_b.py::test_01_asset_registry_upload_security_and_cinematic_stage_isolation` | Một phần — E2E tiêm lỗi ảnh/CG, audio và TTS, vẫn chơi hai mode; không bao phủ mọi loại lỗi media. |
| B05 | Cinematic Replay và Memory Album không tự phát sinh state mutation. | `rp_engine/plugins.py, rp_engine/assets.py, web/components/` | `test_wave4_release_b.py::test_03_cinematic_replay_readonly_and_community_world_packages` | Đạt (offline) — test mock nêu trên; gate toàn phase/live đánh giá riêng |
| B06 | Creator Studio hỗ trợ review, version và export package; publication không tiết lộ private state. | `rp_engine/plugins.py, rp_engine/assets.py, web/components/` | `test_wave4_release_b.py::test_03_cinematic_replay_readonly_and_community_world_packages` | Một phần — test_round3_release kiểm review/hash/version/export và canary; Marketplace và toàn bộ mô hình publication không kiểm. |
| B07 | MVP regression suite vẫn pass với mọi plugin FULL được bật hoặc tắt. | `rp_engine/plugins.py, rp_engine/assets.py, web/components/` | `tests/conftest.py`, 10-file regression with `--mvp-plugins=all-on` / `all-off` | Đạt phạm vi offline — 76 test + 8 subtests ở mỗi cấu hình all-on/all-off, fixture patch initial_state; golden scenario riêng kiểm gameplay và branch. |

## Ablation L7 — tiêu chí độc lập

A: V1 chưa có L7; B: A + Genrebook + Culturebook; C: B + Situationbook + contrastive examples; D: C + Appraisal Profile và Appraisal Engine; E: D + toàn bộ Cognitive Knowledge Router. Cùng tập test giữ ngoài retrieval, model/provider, budget và policy; ACL và boundary luôn bật. Đo chất lượng, lỗi diễn giải, độ trễ và token cho từng cấu hình; các cấu hình phải có dấu vết thành phần thực tế phân biệt và phát hiện được alias. Không thay thế kết quả thực nghiệm bằng số giả.

## Ghi nhận kiểm thử

### Round 1 — kiểm tra độc lập

- HEAD `347c50e2bb6b667624ef26db70c8cb5dde11a421`, working tree chưa commit. Bộ pytest cuối `RP_MODE=mock`, `RP_EMBEDDING_MODE=local`, `HF_HUB_OFFLINE=1`, Python `.runtime/qa-offline`, dùng `.runtime/run-pytest-loopback.py` để chặn mạng ngoài loopback: **170 passed, 8 subtests** trong 102,90 giây. Chạy ngoài sandbox vì các test loopback bị chặn/treo trong sandbox; không gọi provider live.
- SHA-256 source manifest trước và sau lượt cuối giống nhau: `bd272a5c153dbf0d8f13a8207e78a48e21c2d7983e4054caf3da729c987fdef3`, trên 116 đường dẫn tracked và untracked không ignore, trừ tài liệu này. Thuật toán: sắp xếp đường dẫn, nối UTF-8 path + NUL + SHA-256 raw từng file, rồi SHA-256 chuỗi nối. Đây là snapshot working tree, không phải commit ID.
- A07: Playwright độc lập với backend mock riêng trên loopback **1 passed**; phạm vi assertion như hàng A07. Lần đầu trong sandbox thất bại vì `ERR_NETWORK_ACCESS_DENIED`, lượt ngoài sandbox thành công. Không chạy lại toàn bộ frontend ở round này; 14/14 bên dưới là evidence đợt trước, không gán cho snapshot mới.
- Test round 1 kiểm commit, abort, event write fault, retry, restart, migration save cũ, cap 2 calls và prompt mock. Kiểm thử mô phỏng không khẳng định chất lượng live; các khoảng trống kiến trúc và coverage được giữ ở từng hàng. Living World và Marketplace hoãn.

Baseline `eb5769e`: `.venv/Scripts/python.exe -m pytest -q` ngoài sandbox, **156 passed + 8 subtests** trong 51,02 giây. E2E **13/13** do điều phối viên xác nhận trước lượt này; chưa tái chạy độc lập. Test pass không tự đóng exit gate.

Kiểm tra cài mới offline `pip install --no-index -e ".[test,onnx,live]" --no-build-isolation` thất bại do thiếu `bdist_wheel`/wheel cache; sau đó cài thành công hai venv mới từ registry/cache: `.[test]` và `.[test,onnx,live]`.

Đợt đầu: kiểm tra ONNX adapter với embedder giả, PASS vector 384 chiều và tiền tố `query:`/`passage:`; lúc đó chưa có model cục bộ. Đợt sau đã kiểm tra ONNX thật như ghi bên dưới.

Ablation baseline không hợp lệ: core config 1–3 trả số giả; L7 D/E cùng mode `full`. Tại baseline đợt đầu index FTS5/sqlite-vec được tạo lại trong bộ nhớ; kết quả đợt sau với index lưu SQLite được ghi riêng bên dưới.


### Kiểm tra venv core

Cài `.[test]` trong `.runtime/qa-core`; `RP_MODE=mock`, `RP_EMBEDDING_MODE=local`, `HF_HUB_OFFLINE=1`; `pytest -q -k "not test_02_sqlite_vec_rag_acl_memory_lifecycle_and_onnx_fallback and not test_benchmark_harness_inprocess_mock"`: **134 passed, 21 skipped, 2 deselected, 8 subtests**; 44,44 giây. Một ca cần fastembed được loại khỏi core, một ca benchmark bị loại vì đang sửa song song; skips là giới hạn phạm vi, không tính pass.

### Kiểm tra venv đầy đủ

Cài `.[test,onnx,live]` trong `.runtime/qa-offline`; cùng biến offline; kiểm tra bộ pytest khi benchmark đang được sửa thu được **155 passed, 1 failed, 8 subtests**; fail `test_benchmark_harness_inprocess_mock`, không đại diện baseline hay phiên bản sửa cuối. Kết quả đợt đầu sau sửa là **159 passed, 8 subtests**; đây là lịch sử, không phải nghiệm thu cuối đợt này. Đợt đầu chỉ kiểm ONNX adapter giả lập; đợt sau có chạy ONNX thật offline như ghi bên dưới. Không gọi provider live.

### Kiểm tra fault injection ablation

Chạy lại `.runtime/qa-offline/Scripts/python.exe scripts/benchmark.py --ablation --mode mock` với `PYTHONUTF8=1`, `HF_HUB_OFFLINE=1`, `RP_MODE=mock`, `RP_EMBEDDING_MODE=local`: 10 cấu hình × 9 lượt; mỗi cấu hình có 9/9 bản ghi, mỗi lượt có checks, latency, token_cost, stage_metrics và trace. Benchmark cuối: core 1–4 mỗi cấu hình 9 `model_output`, không commit state; core 5 và L7 A–E mỗi cấu hình 9 `committed`. Core 1/2: 1 call/lượt; core 3/4: 2; core 5 và L7 A–E: 8 lượt 2 call, 1 lượt 0 call. Fault injection sao chép toàn bộ trace core 1→2, L7 D→E và một lượt B→C đều bị verifier phát hiện. Chỉ là mock, chưa có đánh giá chất lượng live hoặc chấm người.

Lần chạy PowerShell đầu mặc định cp1252 lỗi xuất JSON tiếng Việt; sau sửa, chạy lại không đặt PYTHONUTF8 và pipe sang file, parse JSON thành công.


## Nghiệm thu bước 4–6 — runtime và giới hạn

- Python QA `.runtime/qa-offline` được cài mới `.[test,onnx,live]`; các lượt dùng `RP_MODE=mock`, `RP_EMBEDDING_MODE=local`, `HF_HUB_OFFLINE=1`. Cài SDK live chỉ để kiểm thử với `httpx.MockTransport`: không gọi provider live. Node 24.19.0, npm 11.17.0; Next.js production build chạy qua ngoài sandbox sau lỗi quyền ghi EPERM trong sandbox.
- Bộ Python cuối trong venv này: **164 passed, 8 subtests** (80,54 giây; tái chạy sau khi runtime ổn định). E2E độc lập cuối `npm run test:e2e` trên backend mock riêng: **14 passed** trong một lần chạy (31,2 giây), gồm 13 ca trước và ca chọn model. Build production pass; không chạy Marketplace thật.
- Index: trên bộ 61 ký ức, 4 truy vấn × 20 lần, kết quả top-5 persistent giống transient trong cả 4 truy vấn, 2/2 nhãn, 0 rò ACL; xác nhận FTS5 và vec0 vật lý trong SQLite, 2 lượt sync và 58 lượt read có quyền. Canary trái ACL không xuất hiện trong FTS của actor; đổi 3→4 chiều và đổi model cùng chiều đều rebuild đúng. Với DB tạo trước sửa: migration, lượt mới, full retry, lượt trên fork, switch, import export cũ và restart đều qua; ký ức riêng fork không xuất hiện ở nhánh gốc.
- ONNX thật chạy từ weights E5-small cache cục bộ, `HF_HUB_OFFLINE=1`, profile 384 chiều; cùng corpus và truy vấn như trên, top-5 khớp transient/persistent 4/4, 2/2 nhãn, 0 rò ACL. Cold sync 24,569/20,123 ms; warm median 4,511/5,358/5,122 ms so transient 3,038/3,029/3,094 ms. Tập nhỏ và cache ấm không là benchmark production; persistent không được chứng minh nhanh hơn.
- Model Studio: lựa chọn persist qua restart, bị từ chối nếu model không hợp lệ hoặc player scope; hai request SDK qua MockTransport và generation metrics mang đúng model ID, canary key không có trong response hoặc SQLite. Không đánh giá chất lượng provider thật.
- **Chưa đạt/hoãn:** pilot live, chi phí/token thực và chất lượng văn xuôi thật chưa đo; human-rated dialogue quality chưa có người chấm; Marketplace hoãn. Các exit gate phase hoặc Release vẫn giữ những phần thiếu nêu trong từng hàng và tài liệu nguồn; E2E mô phỏng không chứng minh toàn bộ sản phẩm.

- Dấu vết mã khi QA: HEAD `eb5769e3a6d17faadbcf38e47203d9c4a824f0a5`, working tree có thay đổi chưa commit; SHA-256 manifest `62a6682a6205045605a9798a4e6e8dde1d53c38bdb97709af12b18730b37d35e` trên 112 file Git tracked và file mới không bị ignore, trừ chính tài liệu này. Thuật toán: sắp xếp đường dẫn, nối UTF-8 path + NUL + SHA-256 raw từng file, sau đó SHA-256 chuỗi nối. Danh sách hash file lưu `.runtime/qa-source-manifest.txt` (không commit). Hash này không phải commit ID.

### Tiêu chí kiểm tra độc lập — rounds 2–4 (trước nghiệm thu)

- **Round 2:** Entity Proposal chỉ trở thành canon sau kiểm tra extensibility, ID trùng, liên thông địa điểm và xung đột lore; kiểm commit, restart và fork. Attention phải ảnh hưởng bước nhận thức sau accessibility. Director theo dõi tension, conflict, pacing, novelty, unresolved plots và repetition, chỉ đề xuất cơ hội hoặc sự kiện DES định kỳ, không ép ý chí NPC và không thêm model call. Character Development phải thể hiện năm nhóm tốc độ khác nhau, không suy ra từ tên trường.
- **Round 3:** Kiểm hành vi thật và state trước/sau đối với Lorebook, Author’s Note, trace và timeout/cancel/reconnect/invalid output; kiểm fallback media, mobile, keyboard/focus/reduced motion/contrast; bật/tắt toàn bộ plugins với save/branch và regression MVP; package review/version/export phải loại session, private memory, BYOK và debug trace. Marketplace không thuộc phạm vi đợt này.
- **Round 4:** Retrieval song ngữ trên tập truy vấn giữ ngoài retrieval, kiểm metadata filtering và ACL trước xếp hạng; ablation Core và L7 A–E có dấu vết phân biệt, báo cáo quan sát được, mẫu chấm mù và điểm người chấm pending; kiểm RAG và 101 lượt. Chạy lại backend, build, typecheck, lint và E2E trên manifest source ổn định. Mock không chứng minh chất lượng provider live.

Các tiêu chí trên là kế hoạch kiểm tra, không phải kết quả đạt. Audit ban đầu: `scripts/benchmark_rag.py` đo truy xuất memory với bốn truy vấn tiếng Việt lặp, không chứng minh retrieval tri thức song ngữ có metadata filter; test client hiện có chưa bao phủ tất cả tiêu chí Round 3.

### Round 2 — kiểm tra tập trung độc lập

Bộ `tests/test_round2_living_world.py tests/test_world.py tests/test_parser.py tests/test_simulation_suite.py` chạy mock offline bằng guard chỉ cho loopback, ngoài sandbox: **38 passed, 8 subtests**. Kiểm tra độc lập `.runtime/qa-round2-independent.py`: từ chối location ngoài extensibility, tên/ID trùng tên đã có, tên dự trữ, thêm cạnh trái phép và từ khóa mâu thuẫn lore; ban đầu phát hiện lỗi bỏ dấu tiếng Việt khi so từ khóa, sau khi sửa chạy lại **1 passed**. Lore conflict hiện phụ thuộc danh sách tên dự trữ/từ khóa khai báo, không phải suy luận ngữ nghĩa tổng quát. Test mở rộng sau đó kiểm habit, trait và impulse làm đổi điểm cùng admission; relationships/beliefs thay đổi qua reducer, còn identity được giữ nguyên qua 240 episode. Runtime chưa có quy tắc cập nhật identity, vì vậy không chứng minh identity có thể thay đổi rất chậm. Đây là kết quả tập trung, không thay thế full regression cuối.

### Round 3 — kiểm tra backend tập trung độc lập

`tests/test_round3_release.py`, `test_level9_presentation.py`, `test_wave4_release_b.py`, `test_api.py` cùng `test_round2_living_world.py`: **28 passed** ngoài sandbox, mock và guard loopback. Test package kiểm tra export bỏ canary private memory/API key, version/hash review, từ chối hash cũ và phiên bản trùng, và package cũ bất biến. Golden scenario ba lượt với toàn bộ module bật/tắt có retry, restart và switch branch; test này riêng lẻ không đại diện toàn bộ regression MVP. Kiểm tra E2E, failure recovery, accessibility và toàn bộ MVP hai cấu hình được ghi riêng sau khi tái kiểm độc lập.

Regression MVP độc lập chạy cùng 10 file API, decision, memory, memory index, parser, properties, service, simulation, store, world, với `--mvp-plugins=all-on` và `--mvp-plugins=all-off` (fixture thay cấu hình `initial_state` trước collection): **76 passed + 8 subtests mỗi cấu hình**, tương ứng 44,51 và 45,90 giây; guard loopback, mock. Golden scenario riêng xác minh cấu hình, tiến trình, retry và branch. Đây là phạm vi offline được chạy, không phải chứng cứ provider live.

### Round 4 — retrieval độc lập bước đầu

`python -m scripts.benchmark_knowledge`, mock và local embedding: tập gồm bốn cặp truy vấn ngữ nghĩa vi-VN/en-US có nhãn cùng hai trường hợp âm tính theo event kind; top-3 **vi 3/4, en 4/4**, không có vi phạm filter trong hai mẫu âm tính. Truy vấn được loại khỏi corpus theo so khớp exact sau chuẩn hóa; tập nhỏ, một ca vi `polite_deferral` trượt, và ranking terms đã được tinh chỉnh trong đợt này, vì vậy đây là bằng chứng phát triển chứ không phải ước lượng tổng quát. `test_bilingual_retrieval.py` cùng 16 nhóm Level 7: **25 passed** ngoài sandbox qua guard loopback, gồm kiểm thử metadata và ACL; kiểm định độc lập trên tập lớn hơn vẫn cần thiết.

### Round 4 — kết quả cuối trên source ổn định

- Manifest SHA-256 `3370a9d960b8c5332c2fc28eccb4f015fc47276c4cbb0dcfcd58f4656c6496c5` trước và sau các lượt cuối, 124 file tracked và untracked không ignore, trừ tài liệu này. Thuật toán: sắp xếp path UTF-8, nối path + NUL + SHA-256 nội dung raw, rồi băm chuỗi nối. HEAD `347c50e2bb6b667624ef26db70c8cb5dde11a421`; working tree chưa commit.
- Full Python mock, local embedding, HF offline, guard loopback và ngoài sandbox: **187 passed, 8 subtests** (98,18 giây); có test 101 lượt. Full Playwright production trên backend mock độc lập: **16 passed** (41,1 giây). Production build, TypeScript, Ruff và `git diff --check` pass; build/typecheck trước khi chuẩn hóa line ending tsconfig, kiểm browser và Python trên manifest cuối.
- Ablation độc lập `scripts.benchmark --ablation`: 10 cấu hình × 9 lượt, điểm human đều `pending`, không có score bịa; báo cáo `.runtime/qa-final/ablation.json`. Chạy mock đồng thời regression nên latency không đại diện benchmark hiệu năng. RAG local256 và ONNX384 là kết quả do implementer chạy, không tái khẳng định độc lập trong đợt này. Không chạy provider live hay Marketplace.
- Failure recovery, A06/A16 vẫn một phần: không có browser assertion đầy đủ cho timeout, cancel, reconnect và invalid output so sánh toàn bộ state. Contrast chỉ lấy mẫu token; mobile không chứng minh mọi thao tác. Không coi test mock hoặc nhãn tính năng là bằng chứng release gate hoàn chỉnh.
