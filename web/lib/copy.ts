import type { Generation, Intent, Scenario, Segment, VisibilityScope } from "./api";

export const scenarios: Record<Scenario, string> = {
  golden: "Kịch bản vàng",
  locked: "Cửa bếp bị khóa",
  rainy_evening: "Chiều mưa rơi",
};

export const intentLabels: Record<Intent, string> = {
  say: "Nói",
  open: "Mở cửa",
  close: "Đóng cửa",
  move: "Di chuyển",
  emote: "Cử chỉ",
  take: "Nhặt",
  drop: "Đặt",
  use: "Dùng",
  interact: "Tác động",
  thought: "Suy nghĩ",
  wait: "Chờ",
  invite: "Mời",
  look: "Quan sát",
};

export const scopeLabels: Record<VisibilityScope, string> = {
  player: "Người chơi",
  author: "Tác giả",
  debug: "Chẩn đoán",
};

export const characterStatusLabels: Record<string, { label: string; tone: "green" | "warm" | "neutral" }> = {
  awake: { label: "Đang rảnh", tone: "green" },
  busy: { label: "Đang bận", tone: "warm" },
  sleeping: { label: "Đang ngủ", tone: "neutral" },
  unknown: { label: "Chưa rõ", tone: "neutral" },
};

export const timeOfDayLabels: Record<string, string> = {
  morning: "Buổi sáng",
  afternoon: "Buổi chiều",
  evening: "Buổi tối",
  night: "Ban đêm",
};

export const messageKindLabels: Record<string, string> = {
  user: "Bạn",
  npc: "Lời thoại",
  action: "Cử chỉ",
  narration: "Diễn biến",
  system: "Thông báo",
  speech: "Lời nói",
};

export const stages = [
  ["queued", "Đã tiếp nhận"],
  ["cognition", "Hiểu tình huống"],
  ["decision", "Mô phỏng hành động"],
  ["expression", "Tạo phản hồi"],
  ["validation", "Kiểm tra phản hồi"],
] as const;

export const stageIndex = (stage: string) => stages.findIndex(([key]) => key === stage);

export function stageCopy(generation: Generation) {
  if (generation.status === "committed") return "Đã ghi nhận";
  if (generation.status === "failed") return "Không hoàn tất";
  return stages[stageIndex(generation.stage)]?.[1] ?? "Đang xử lý";
}

const first: Segment[] = [
  {
    kind: "say",
    target: "alice",
    topic: "ask_about_bella",
    text: "Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.",
  },
];
const second: Segment[] = [
  { kind: "open", target: "kitchen_door" },
  { kind: "move", target: "kitchen" },
  {
    kind: "say",
    target: "bella",
    topic: "explain_absence",
    text: "Tôi xin lỗi chuyện hôm qua. Mẹ tôi phải nhập viện đột xuất nên tôi không đến được.",
  },
];
const third: Segment[] = [
  { kind: "say", target: "bella", topic: "mother_recovered", text: "Mẹ tôi ổn rồi." },
  { kind: "invite", target: "alice" },
  { kind: "invite", target: "celine" },
  { kind: "say", target: "bella", topic: "no_pressure", text: "Cậu không cần phải tha thứ ngay đâu." },
];
const cafeFirst: Segment[] = [
  { kind: "take", target: "storage_key" },
  { kind: "use", target: "storage_key" },
  { kind: "open", target: "storage_door" },
  { kind: "say", target: "minh", text: "Chào Minh, nghe nói quán sắp đóng cửa à?" },
];

export const examples: Record<Scenario, { label: string; segments: Segment[] }[]> = {
  golden: [
    { label: "01 · Hỏi Alice", segments: first },
    { label: "02 · Sang bếp", segments: second },
    { label: "03 · Mời vào bếp", segments: third },
  ],
  locked: [{ label: "Thử đi qua cửa khóa", segments: second }],
  rainy_evening: [{ label: "01 · Mở kho & hỏi Minh", segments: cafeFirst }],
};
