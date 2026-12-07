import type {
  InspectorData,
  InspectorDecisionBatch,
  InspectorQueue,
  InspectorStageMetrics,
  RetryMode,
} from "../lib/api";

const retryLabels: Record<RetryMode, string> = {
  expression: "Viết lại (S2)",
  decision: "Quyết định (S1)",
  full: "Toàn lượt",
};

const latencyFormat = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const costFormat = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 8 });

function latency(ms?: number | null) {
  return ms == null ? "Độ trễ chưa biết" : `${latencyFormat.format(ms)} ms`;
}

function StageMetrics({ label, data, requests }: {
  label: string;
  data?: InspectorStageMetrics;
  requests?: number;
}) {
  const tokens = [
    ["vào", data?.input_tokens ?? data?.usage?.input_tokens],
    ["ra", data?.output_tokens ?? data?.usage?.output_tokens],
    ["cache", data?.cached_input_tokens ?? data?.usage?.cached_input_tokens],
    ["tổng", data?.usage?.total_tokens],
  ].flatMap(([name, count]) => count == null ? [] : [`${name} ${count}`]);
  const cost = data?.cost_usd ?? data?.cost;
  return (
    <div className="stage-metric-card">
      <div className="stage-metric-top">
        <strong>{label}</strong>
        <code>{data?.resolved_model ?? data?.model ?? data?.model_id ?? "Model chưa biết"}</code>
      </div>
      <p className="helper">
        {data?.model && (data.resolved_model ? `Model yêu cầu ${data.model} · ` : "Model được yêu cầu · ")}
        {data?.provider && `${data.provider} · `}
        {requests != null && `${requests} request · `}
        {latency(data?.latency_ms ?? data?.elapsed_ms)} · {cost == null ? "Chi phí chưa biết" : `$${costFormat.format(cost)}`}
      </p>
      <p className="helper">{tokens.length ? `Token ${tokens.join(" · ")}` : "Usage chưa biết"}</p>
    </div>
  );
}

function DecisionBatch({ batch, index }: { batch: InspectorDecisionBatch; index: number }) {
  const result = batch.response ?? batch.error?.metrics;
  return (
    <details className="stage-metric-card">
      <summary>
        Request {index + 1} · <code>{batch.actor_id}</code> · {batch.status === "ok" ? "Có kết quả" : "Lỗi"}
      </summary>
      <p className="helper">
        Revision {batch.revision} · nguồn <code>{batch.source_id}</code>
        {batch.dependency_depth != null && ` · độ sâu nhân quả ${batch.dependency_depth}`}
      </p>
      {batch.error && <p className="helper">Mã lỗi <code>{batch.error.code}</code></p>}
      <StageMetrics label="Decision Model" data={{ ...result, elapsed_ms: batch.elapsed_ms }} requests={1} />
      {batch.candidate_sources && Object.keys(batch.candidate_sources).length > 0 && (
        <p className="helper">Ứng viên {Object.entries(batch.candidate_sources).map(([id, source]) => `${id} (${source})`).join(" · ")}</p>
      )}
      <ul className="mini-list" role="list">
        {batch.questions.map((question) => {
          const answer = batch.response?.answers[question.question_id];
          const options = question.options ?? question.levels ?? [];
          return (
            <li key={question.question_id}>
              <p className="helper">
                <code>{question.kind} · {question.question_id}</code>
                {answer?.probability_yes != null && ` · P(Yes) ${answer.probability_yes}`}
                {answer?.value != null && ` · điểm ${answer.value}`}
                {answer?.selected_id && ` · đề xuất ${answer.selected_id}`}
                {answer?.confidence != null && ` · độ tin cậy ${answer.confidence}`}
                {!answer && " · chưa có kết quả"}
              </p>
              {question.prompt && <p className="helper">{question.prompt}</p>}
              {options.length > 0 && (
                <ul className="mini-list" role="list">
                  {options.map((option) => (
                    <li key={option.id}>
                      {option.label} <code>{option.id}</code>
                      {answer?.probabilities?.[option.id] != null && ` · ${answer.probabilities[option.id]}`}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </details>
  );
}

function QueueTrace({ queue, failed }: { queue: InspectorQueue; failed: boolean }) {
  return (
    <section className="stage-metric-card" aria-label="Hàng đợi hành động">
      <strong>Hàng đợi hành động</strong>
      {failed && <p className="helper">Các bước của lượt lỗi chưa được ghi vào thế giới.</p>}
      <p className="helper">
        {queue.micro_turns.length} bước
        {queue.stop_reason && <> · dừng do <code>{queue.stop_reason}</code></>}
        {queue.expansions != null && ` · ${queue.expansions} lần mở rộng`}
        {queue.pending != null && ` · ${queue.pending} đang chờ`}
      </p>
      {queue.micro_turns.length > 0 && (
        <ol className="mini-list" role="list" aria-label="Thứ tự các bước">
          {queue.micro_turns.map((step) => (
            <li key={step.id}>
              <p className="helper">
                <code>{step.id}</code> · {step.actor_id} · {step.kind} · {step.location} · {step.world_clock} s
                {step.target_id && <> · đích <code>{step.target_id}</code></>}
                {step.payload.caused_by && <> · do <code>{step.payload.caused_by}</code></>}
                {step.payload.outcome && <> · kết quả <code>{step.payload.outcome}</code></>}
                {step.witnesses && <> · chứng kiến {step.witnesses.join(", ") || "không có"}</>}
              </p>
            </li>
          ))}
        </ol>
      )}
      {!!queue.skipped?.length && (
        <details>
          <summary>Bỏ qua {queue.skipped.length} ứng viên</summary>
          <ul className="mini-list" role="list">
            {queue.skipped.map((item, index) => (
              <li key={`${item.source_id}:${item.actor_id}:${item.goal_id}:${index}`}>
                {item.actor_id} · <code>{item.goal_id}</code> · nguồn <code>{item.source_id}</code> · <code>{item.reason}</code>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

export function InspectorDiagnostics({ inspector }: { inspector: InspectorData }) {
  if (inspector.scope !== "debug") return null;
  const { last_attempt: attempt, last_queue: queue, last_metrics: metrics } = inspector;
  const decision = metrics.decision_provider;
  const stages = metrics.lifecycle?.stages;
  return (
    <>
      {attempt && (
        <section className="stage-metric-card" aria-label="Chi tiết lần chạy">
          <strong>Lần chạy {attempt.status === "committed" ? "đã ghi nhận" : "thất bại"}</strong>
          <p className="helper"><code>{attempt.id}</code> · {attempt.stage} · {attempt.api_calls} request tạo văn bản · {latency(metrics.elapsed_ms)}</p>
          {attempt.error && <p className="helper">Mã lỗi <code>{attempt.error}</code></p>}
          {attempt.retry_of && (
            <p className="helper">
              Thử lại {attempt.retry_mode ? retryLabels[attempt.retry_mode] : "(chưa rõ chế độ)"} · từ <code>{attempt.retry_of}</code>
            </p>
          )}
        </section>
      )}
      {(metrics.cognition || stages?.includes("COGNITION")) && (
        <StageMetrics label="Cognition" data={metrics.cognition} requests={1} />
      )}
      {decision && (
        <section className="stage-metric-card" aria-label="Decision Model">
          <strong>Decision Model</strong>
          <p className="helper">
            {decision.requests} request · {latency(decision.elapsed_ms)}
            {decision.reused_plan ? " · dùng lại kế hoạch" : decision.policy && ` · ${decision.policy}`}
          </p>
          {decision.batches?.map((batch, index) => <DecisionBatch key={index} batch={batch} index={index} />)}
        </section>
      )}
      {(metrics.expression || stages?.includes("EXPRESSION")) && (
        <StageMetrics label="Expression" data={metrics.expression} requests={1} />
      )}
      {queue && <QueueTrace queue={queue} failed={attempt?.status === "failed"} />}
    </>
  );
}
