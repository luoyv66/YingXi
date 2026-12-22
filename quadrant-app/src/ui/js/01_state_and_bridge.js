const STREAM_API_BASE = "http://127.0.0.1:18791";
const MODEL_SVGS = {"claude": "<svg height=\"1em\" style=\"flex:none;line-height:1\" viewBox=\"0 0 24 24\" width=\"1em\" xmlns=\"http://www.w3.org/2000/svg\"><title>Claude</title><path d=\"M4.709 15.955l4.72-2.647.08-.23-.08-.128H9.2l-.79-.048-2.698-.073-2.339-.097-2.266-.122-.571-.121L0 11.784l.055-.352.48-.321.686.06 1.52.103 2.278.158 1.652.097 2.449.255h.389l.055-.157-.134-.098-.103-.097-2.358-1.596-2.552-1.688-1.336-.972-.724-.491-.364-.462-.158-1.008.656-.722.881.06.225.061.893.686 1.908 1.476 2.491 1.833.365.304.145-.103.019-.073-.164-.274-1.355-2.446-1.446-2.49-.644-1.032-.17-.619a2.97 2.97 0 01-.104-.729L6.283.134 6.696 0l.996.134.42.364.62 1.414 1.002 2.229 1.555 3.03.456.898.243.832.091.255h.158V9.01l.128-1.706.237-2.095.23-2.695.08-.76.376-.91.747-.492.584.28.48.685-.067.444-.286 1.851-.559 2.903-.364 1.942h.212l.243-.242.985-1.306 1.652-2.064.73-.82.85-.904.547-.431h1.033l.76 1.129-.34 1.166-1.064 1.347-.881 1.142-1.264 1.7-.79 1.36.073.11.188-.02 2.856-.606 1.543-.28 1.841-.315.833.388.091.395-.328.807-1.969.486-2.309.462-3.439.813-.042.03.049.061 1.549.146.662.036h1.622l3.02.225.79.522.474.638-.079.485-1.215.62-1.64-.389-3.829-.91-1.312-.329h-.182v.11l1.093 1.068 2.006 1.81 2.509 2.33.127.578-.322.455-.34-.049-2.205-1.657-.851-.747-1.926-1.62h-.128v.17l.444.649 2.345 3.521.122 1.08-.17.353-.608.213-.668-.122-1.374-1.925-1.415-2.167-1.143-1.943-.14.08-.674 7.254-.316.37-.729.28-.607-.461-.322-.747.322-1.476.389-1.924.315-1.53.286-1.9.17-.632-.012-.042-.14.018-1.434 1.967-2.18 2.945-1.726 1.845-.414.164-.717-.37.067-.662.401-.589 2.388-3.036 1.44-1.882.93-1.086-.006-.158h-.055L4.132 18.56l-1.13.146-.487-.456.061-.746.231-.243 1.908-1.312-.006.006z\" fill=\"#D97757\" fill-rule=\"nonzero\"></path></svg>", "deepseek": "<svg height=\"1em\" style=\"flex:none;line-height:1\" viewBox=\"0 0 24 24\" width=\"1em\" xmlns=\"http://www.w3.org/2000/svg\"><title>DeepSeek</title><path d=\"M23.748 4.482c-.254-.124-.364.113-.512.234-.051.039-.094.09-.137.136-.372.397-.806.657-1.373.626-.829-.046-1.537.214-2.163.848-.133-.782-.575-1.248-1.247-1.548-.352-.156-.708-.311-.955-.65-.172-.241-.219-.51-.305-.774-.055-.16-.11-.323-.293-.35-.2-.031-.278.136-.356.276-.313.572-.434 1.202-.422 1.84.027 1.436.633 2.58 1.838 3.393.137.093.172.187.129.323-.082.28-.18.552-.266.833-.055.179-.137.217-.329.14a5.526 5.526 0 01-1.736-1.18c-.857-.828-1.631-1.742-2.597-2.458a11.365 11.365 0 00-.689-.471c-.985-.957.13-1.743.388-1.836.27-.098.093-.432-.779-.428-.872.004-1.67.295-2.687.684a3.055 3.055 0 01-.465.137 9.597 9.597 0 00-2.883-.102c-1.885.21-3.39 1.102-4.497 2.623C.082 8.606-.231 10.684.152 12.85c.403 2.284 1.569 4.175 3.36 5.653 1.858 1.533 3.997 2.284 6.438 2.14 1.482-.085 3.133-.284 4.994-1.86.47.234.962.327 1.78.397.63.059 1.236-.03 1.705-.128.735-.156.684-.837.419-.961-2.155-1.004-1.682-.595-2.113-.926 1.096-1.296 2.746-2.642 3.392-7.003.05-.347.007-.565 0-.845-.004-.17.035-.237.23-.256a4.173 4.173 0 001.545-.475c1.396-.763 1.96-2.015 2.093-3.517.02-.23-.004-.467-.247-.588zM11.581 18c-2.089-1.642-3.102-2.183-3.52-2.16-.392.024-.321.471-.235.763.09.288.207.486.371.739.114.167.192.416-.113.603-.673.416-1.842-.14-1.897-.167-1.361-.802-2.5-1.86-3.301-3.307-.774-1.393-1.224-2.887-1.298-4.482-.02-.386.093-.522.477-.592a4.696 4.696 0 011.529-.039c2.132.312 3.946 1.265 5.468 2.774.868.86 1.525 1.887 2.202 2.891.72 1.066 1.494 2.082 2.48 2.914.348.292.625.514.891.677-.802.09-2.14.11-3.054-.614zm1-6.44a.306.306 0 01.415-.287.302.302 0 01.2.288.306.306 0 01-.31.307.303.303 0 01-.304-.308zm3.11 1.596c-.2.081-.399.151-.59.16a1.245 1.245 0 01-.798-.254c-.274-.23-.47-.358-.552-.758a1.73 1.73 0 01.016-.588c.07-.327-.008-.537-.239-.727-.187-.156-.426-.199-.688-.199a.559.559 0 01-.254-.078c-.11-.054-.2-.19-.114-.358.028-.054.16-.186.192-.21.356-.202.767-.136 1.146.016.352.144.618.408 1.001.782.391.451.462.576.685.914.176.265.336.537.445.848.067.195-.019.354-.25.452z\" fill=\"#4D6BFE\"></path></svg>", "openai": "<svg fill=\"currentColor\" fill-rule=\"evenodd\" height=\"1em\" style=\"flex:none;line-height:1\" viewBox=\"0 0 24 24\" width=\"1em\" xmlns=\"http://www.w3.org/2000/svg\"><title>OpenAI</title><path d=\"M9.205 8.658v-2.26c0-.19.072-.333.238-.428l4.543-2.616c.619-.357 1.356-.523 2.117-.523 2.854 0 4.662 2.212 4.662 4.566 0 .167 0 .357-.024.547l-4.71-2.759a.797.797 0 00-.856 0l-5.97 3.473zm10.609 8.8V12.06c0-.333-.143-.57-.429-.737l-5.97-3.473 1.95-1.118a.433.433 0 01.476 0l4.543 2.617c1.309.76 2.189 2.378 2.189 3.948 0 1.808-1.07 3.473-2.76 4.163zM7.802 12.703l-1.95-1.142c-.167-.095-.239-.238-.239-.428V5.899c0-2.545 1.95-4.472 4.591-4.472 1 0 1.927.333 2.712.928L8.23 5.067c-.285.166-.428.404-.428.737v6.898zM12 15.128l-2.795-1.57v-3.33L12 8.658l2.795 1.57v3.33L12 15.128zm1.796 7.23c-1 0-1.927-.332-2.712-.927l4.686-2.712c.285-.166.428-.404.428-.737v-6.898l1.974 1.142c.167.095.238.238.238.428v5.233c0 2.545-1.974 4.472-4.614 4.472zm-5.637-5.303l-4.544-2.617c-1.308-.761-2.188-2.378-2.188-3.948A4.482 4.482 0 014.21 6.327v5.423c0 .333.143.571.428.738l5.947 3.449-1.95 1.118a.432.432 0 01-.476 0zm-.262 3.9c-2.688 0-4.662-2.021-4.662-4.519 0-.19.024-.38.047-.57l4.686 2.71c.286.167.571.167.856 0l5.97-3.448v2.26c0 .19-.07.333-.237.428l-4.543 2.616c-.619.357-1.356.523-2.117.523zm5.899 2.83a5.947 5.947 0 005.827-4.756C22.287 18.339 24 15.84 24 13.296c0-1.665-.713-3.282-1.998-4.448.119-.5.19-.999.19-1.498 0-3.401-2.759-5.947-5.946-5.947-.642 0-1.26.095-1.88.31A5.962 5.962 0 0010.205 0a5.947 5.947 0 00-5.827 4.757C1.713 5.447 0 7.945 0 10.49c0 1.666.713 3.283 1.998 4.448-.119.5-.19 1-.19 1.499 0 3.401 2.759 5.946 5.946 5.946.642 0 1.26-.095 1.88-.309a5.96 5.96 0 004.162 1.713z\"></path></svg>", "gemini": "<svg height=\"1em\" style=\"flex:none;line-height:1\" viewBox=\"0 0 24 24\" width=\"1em\" xmlns=\"http://www.w3.org/2000/svg\"><title>Gemini</title><path d=\"M20.616 10.835a14.147 14.147 0 01-4.45-3.001 14.111 14.111 0 01-3.678-6.452.503.503 0 00-.975 0 14.134 14.134 0 01-3.679 6.452 14.155 14.155 0 01-4.45 3.001c-.65.28-1.318.505-2.002.678a.502.502 0 000 .975c.684.172 1.35.397 2.002.677a14.147 14.147 0 014.45 3.001 14.112 14.112 0 013.679 6.453.502.502 0 00.975 0c.172-.685.397-1.351.677-2.003a14.145 14.145 0 013.001-4.45 14.113 14.113 0 016.453-3.678.503.503 0 000-.975 13.245 13.245 0 01-2.003-.678z\" fill=\"#3186FF\"></path><path d=\"M20.616 10.835a14.147 14.147 0 01-4.45-3.001 14.111 14.111 0 01-3.678-6.452.503.503 0 00-.975 0 14.134 14.134 0 01-3.679 6.452 14.155 14.155 0 01-4.45 3.001c-.65.28-1.318.505-2.002.678a.502.502 0 000 .975c.684.172 1.35.397 2.002.677a14.147 14.147 0 014.45 3.001 14.112 14.112 0 013.679 6.453.502.502 0 00.975 0c.172-.685.397-1.351.677-2.003a14.145 14.145 0 013.001-4.45 14.113 14.113 0 016.453-3.678.503.503 0 000-.975 13.245 13.245 0 01-2.003-.678z\" fill=\"url(#lobe-icons-gemini-0-_R_0_)\"></path><path d=\"M20.616 10.835a14.147 14.147 0 01-4.45-3.001 14.111 14.111 0 01-3.678-6.452.503.503 0 00-.975 0 14.134 14.134 0 01-3.679 6.452 14.155 14.155 0 01-4.45 3.001c-.65.28-1.318.505-2.002.678a.502.502 0 000 .975c.684.172 1.35.397 2.002.677a14.147 14.147 0 014.45 3.001 14.112 14.112 0 013.679 6.453.502.502 0 00.975 0c.172-.685.397-1.351.677-2.003a14.145 14.145 0 013.001-4.45 14.113 14.113 0 016.453-3.678.503.503 0 000-.975 13.245 13.245 0 01-2.003-.678z\" fill=\"url(#lobe-icons-gemini-1-_R_0_)\"></path><path d=\"M20.616 10.835a14.147 14.147 0 01-4.45-3.001 14.111 14.111 0 01-3.678-6.452.503.503 0 00-.975 0 14.134 14.134 0 01-3.679 6.452 14.155 14.155 0 01-4.45 3.001c-.65.28-1.318.505-2.002.678a.502.502 0 000 .975c.684.172 1.35.397 2.002.677a14.147 14.147 0 014.45 3.001 14.112 14.112 0 013.679 6.453.502.502 0 00.975 0c.172-.685.397-1.351.677-2.003a14.145 14.145 0 013.001-4.45 14.113 14.113 0 016.453-3.678.503.503 0 000-.975 13.245 13.245 0 01-2.003-.678z\" fill=\"url(#lobe-icons-gemini-2-_R_0_)\"></path><defs><linearGradient gradientUnits=\"userSpaceOnUse\" id=\"lobe-icons-gemini-0-_R_0_\" x1=\"7\" x2=\"11\" y1=\"15.5\" y2=\"12\"><stop stop-color=\"#08B962\"></stop><stop offset=\"1\" stop-color=\"#08B962\" stop-opacity=\"0\"></stop></linearGradient><linearGradient gradientUnits=\"userSpaceOnUse\" id=\"lobe-icons-gemini-1-_R_0_\" x1=\"8\" x2=\"11.5\" y1=\"5.5\" y2=\"11\"><stop stop-color=\"#F94543\"></stop><stop offset=\"1\" stop-color=\"#F94543\" stop-opacity=\"0\"></stop></linearGradient><linearGradient gradientUnits=\"userSpaceOnUse\" id=\"lobe-icons-gemini-2-_R_0_\" x1=\"3.5\" x2=\"17.5\" y1=\"13.5\" y2=\"12\"><stop stop-color=\"#FABC12\"></stop><stop offset=\".46\" stop-color=\"#FABC12\" stop-opacity=\"0\"></stop></linearGradient></defs></svg>"};

const SOCIAL_SVGS = {"wechat": "<svg viewBox=\"0 0 28 28\" xmlns=\"http://www.w3.org/2000/svg\"><rect width=\"28\" height=\"28\" rx=\"6.5\" fill=\"#07C160\"/><g transform=\"translate(3,3) scale(0.916)\"><path fill=\"#ffffff\" d=\"M18.575 13.711a.91.91 0 0 0 .898-.898a.895.895 0 0 0-.898-.898a.894.894 0 0 0-.898.898c0 .5.4.898.898.898m-4.425 0a.91.91 0 0 0 .898-.898c0-.498-.4-.898-.898-.898a.894.894 0 0 0-.898.898c0 .5.399.898.898.898m6.567 5.04a.35.35 0 0 0-.172.37c0 .048 0 .098.025.147c.098.417.294 1.081.294 1.106c0 .073.025.122.025.172a.22.22 0 0 1-.221.22c-.05 0-.074-.024-.123-.048l-1.449-.836a.8.8 0 0 0-.344-.098c-.073 0-.147 0-.196.024c-.688.197-1.4.295-2.161.295c-3.66 0-6.607-2.457-6.607-5.505s2.947-5.505 6.607-5.505c3.659 0 6.606 2.458 6.606 5.505c0 1.647-.884 3.146-2.284 4.154M16.674 8.099a9 9 0 0 0-.28-.005c-4.174 0-7.606 2.86-7.606 6.505c0 .554.08 1.09.228 1.6h-.089a10 10 0 0 1-2.584-.368c-.074-.025-.148-.025-.222-.025a.83.83 0 0 0-.419.123l-1.747 1.005a.35.35 0 0 1-.148.05a.273.273 0 0 1-.27-.27c0-.074.024-.123.049-.197c.024-.024.246-.834.369-1.324c0-.05.024-.123.024-.172a.56.56 0 0 0-.221-.441C2.059 13.376 1 11.586 1 9.599C1.001 5.944 4.571 3 8.951 3c3.765 0 6.93 2.169 7.723 5.098m-5.154.418c.573 0 1.026-.477 1.026-1.026c0-.573-.453-1.026-1.026-1.026s-1.026.453-1.026 1.026s.453 1.026 1.026 1.026m-5.26 0c.573 0 1.027-.477 1.027-1.026c0-.573-.454-1.026-1.027-1.026c-.572 0-1.026.453-1.026 1.026s.454 1.026 1.026 1.026\"/></g></svg>", "qq": "<svg viewBox=\"0 0 28 28\" xmlns=\"http://www.w3.org/2000/svg\"><rect width=\"28\" height=\"28\" rx=\"6.5\" fill=\"#12B7F5\"/><g transform=\"translate(5.2,3.6) scale(0.040)\"><path fill=\"#FFFFFF\" d=\"M433.754 420.445c-11.526 1.393-44.86-52.741-44.86-52.741c0 31.345-16.136 72.247-51.051 101.786c16.842 5.192 54.843 19.167 45.803 34.421c-7.316 12.343-125.51 7.881-159.632 4.037c-34.122 3.844-152.316 8.306-159.632-4.037c-9.045-15.25 28.918-29.214 45.783-34.415c-34.92-29.539-51.059-70.445-51.059-101.792c0 0-33.334 54.134-44.859 52.741c-5.37-.65-12.424-29.644 9.347-99.704c10.261-33.024 21.995-60.478 40.144-105.779C60.683 98.063 108.982.006 224 0c113.737.006 163.156 96.133 160.264 214.963c18.118 45.223 29.912 72.85 40.144 105.778c21.768 70.06 14.716 99.053 9.346 99.704\"/></g></svg>"};
function socialIconNode(key, size = 24) {
  const w = document.createElement('span');
  w.className = 'model-svg';
  w.style.width = size + 'px';
  w.style.height = size + 'px';
  w.innerHTML = SOCIAL_SVGS[key] || '';
  return w;
}

const MODELS = [
  { id: "claude_cli", name: "Claude", desc: "Anthropic Claude CLI", icon: "claude" },
  { id: "deepseek_api", name: "DeepSeek", desc: "DeepSeek 官方 API", icon: "deepseek" },
  { id: "codex_cli", name: "OpenAI Codex", desc: "OpenAI / GPT Codex", icon: "openai" },
  { id: "auto", name: "智能自动 (Gemini/Auto)", desc: "自动优先本机可用模型", icon: "gemini" },
];

function allCatalogModels() {
  const cat = S.modelCatalog || {};
  return [...(cat.inlineModels || [])];
}

const MODULE_MODEL_DEFS = [
  { key: "assistant", icon: "svg:models", label: "AI 助理 · 话题与对话", desc: "今日优先待办、承诺线索跟进及自定义话题对话的记忆模型" },
  { key: "todos", icon: "svg:grid", label: "四象限 · 待办副驾驶", desc: "四象限工作台右侧 AI 副驾驶及单条待办标题提炼的记忆模型" },
  { key: "mainlines", icon: "svg:vein", label: "主线脉络 · 推进与雷达", desc: "倒置汇流树主线 AI 副驾驶、支流拆解及双轨目标雷达的记忆模型" },
  { key: "briefing", icon: "svg:briefing", label: "简报引擎 · 日报与周报", desc: "每日双端简报、每周深度周报后台提炼与简报问答协作的记忆模型" },
  { key: "wechat", icon: "svg:chat", label: "微信 · AI 副驾驶", desc: "所有微信群聊与私聊右侧 AI 副驾驶的默认记忆模型" },
  { key: "qq", icon: "svg:chat", label: "QQ · AI 副驾驶", desc: "所有 QQ 群聊与私聊右侧 AI 副驾驶的默认记忆模型" },
  { key: "profile", icon: "svg:user", label: "识人档案 · 群与成员剖析", desc: "人物画像、群生态档案与群成员深度剖析的专属记忆模型" },
  { key: "tasks", icon: "svg:tasks", label: "任务中心 · 批量与定时队列", desc: "后台批量建档队列与定时自动增量更新任务的专属记忆模型" }
];

function inferModuleSlotFromSessionKey(sessionKey) {
  const k = String(sessionKey || "");
  if (k.startsWith("module::")) return k.slice(8);
  if (k === "__global__") return "__global__";
  if (k === "todos_copilot" || k === "todos") return "todos";
  if (k === "mainline_copilot" || k.startsWith("mainline::") || k === "mainlines") return "mainlines";
  if (k === "briefing") return "briefing";
  if (k === "batch_tasks" || k === "tasks") return "tasks";
  if (k.startsWith("profile::") || k === "profile") return "profile";
  if (k.startsWith("copilot::")) {
    const rawChat = k.slice(9);
    const isQ = /^\[QQ\]/i.test(rawChat) || qqSessions().some(s => (s.title || s.name) === rawChat || s.username === rawChat);
    return isQ ? "qq" : "wechat";
  }
  if (UI.module === "todos") return "todos";
  if (UI.module === "mainlines") return "mainlines";
  if (UI.module === "wechat") return "wechat";
  if (UI.module === "qq") return "qq";
  if (UI.module === "tasks") return "tasks";
  return "assistant";
}

function getModuleSlotLabel(slot) {
  const hit = MODULE_MODEL_DEFS.find(d => d.key === slot);
  return hit ? hit.label : "当前模块";
}

function currentSessionKey() {
  if (UI.module === "wechat") return UI.selectedWxChat ? ("copilot::" + UI.selectedWxChat) : "module::wechat";
  if (UI.module === "qq") return UI.selectedQqChat ? ("copilot::" + UI.selectedQqChat) : "module::qq";
  if (UI.module === "todos") return "todos_copilot";
  if (UI.module === "mainlines") return UI.activeMainlineId ? ("mainline::" + UI.activeMainlineId) : "mainline_copilot";
  if (UI.module === "tasks") return "batch_tasks";
  if (UI.module === "assistant") return UI.activeTopic || "today";
  return "module::assistant";
}

const EFFORT_META = {
  low: { short: "低", title: "低 (Low)", desc: "极速轻量思考" },
  medium: { short: "中", title: "中 (Medium)", desc: "速度与深度均衡" },
  high: { short: "高", title: "高 (High)", desc: "深度推理思考" },
  xhigh: { short: "超高", title: "超高 (XHigh)", desc: "复杂问题高强推演" },
  max: { short: "最大", title: "最大 (Max)", desc: "极限算力深度攻坚" }
};

function getEffortMeta(eff) {
  const k = String(eff || "").toLowerCase();
  return EFFORT_META[k] || { short: k || "中", title: k || "Medium", desc: "推理思考强度" };
}

function inferModelFamilyGroup(opt) {
  const ic = String((opt && opt.icon) || "").toLowerCase();
  const hay = `${(opt && opt.id) || ""} ${(opt && opt.name) || ""}`.toLowerCase();
  if (ic === "claude" || hay.includes("claude")) return { key: "claude", title: "Claude 系列", icon: "claude" };
  if (ic === "gemini" || hay.includes("gemini") || hay.includes("orchestrator")) return { key: "gemini", title: "Gemini 系列", icon: "gemini" };
  if (ic === "openai" || hay.includes("gpt") || hay.includes("codex") || /\bo[134]\b/.test(hay)) return { key: "openai", title: "GPT / Codex 系列", icon: "openai" };
  if (ic === "deepseek" || hay.includes("deepseek")) return { key: "deepseek", title: "DeepSeek 系列", icon: "deepseek" };
  if (ic === "qwen" || hay.includes("qwen")) return { key: "qwen", title: "Qwen 通义系列", icon: "qwen" };
  if (ic === "kimi" || hay.includes("kimi") || hay.includes("moonshot")) return { key: "kimi", title: "Kimi 系列", icon: "kimi" };
  return { key: ic || "other", title: "其他模型系列", icon: ic || "gemini" };
}

function matchCatalogModelAndImpliedEffort(chosenId, inline) {
  if (!chosenId) return { hit: null, impliedEffort: "" };
  const direct = inline.find(x => x.id === chosenId);
  if (direct) return { hit: direct, impliedEffort: "" };
  for (const item of inline) {
    const emap = item && item.effortModelMap;
    if (emap && typeof emap === "object") {
      for (const [effKey, variantMod] of Object.entries(emap)) {
        if (`${item.engine}::${variantMod}` === chosenId || variantMod === chosenId) {
          return { hit: item, impliedEffort: effKey };
        }
      }
    }
  }
  return { hit: null, impliedEffort: "" };
}

function decorateEntryWithEffort(baseEntry, sessionKey, slot, impliedEffort = "") {
  if (!baseEntry) return { id: "", engine: "", model: "", name: "未配置模型", icon: "gemini", mode: "none", tierLabel: "", ready: false, efforts: [], activeEffort: "" };
  const effList = Array.isArray(baseEntry.efforts) ? baseEntry.efforts : [];
  if (!effList.length) {
    return { ...baseEntry, baseModel: baseEntry.model, activeEffort: "" };
  }
  let rawEff = "";
  if (sessionKey && sessionKey.startsWith("module::")) {
    const mSlot = sessionKey.slice(8);
    rawEff = (S.moduleEfforts && S.moduleEfforts[mSlot]) || "";
  } else if (sessionKey === "__global__") {
    rawEff = (S.moduleEfforts && S.moduleEfforts.__global__) || (S.sessionEfforts && S.sessionEfforts["__global__"]) || "";
  } else if (sessionKey && sessionKey.startsWith("profile::")) {
    const rawChat = sessionKey.slice(9).split("::")[0];
    const isQ = /^\[QQ\]/i.test(rawChat) || qqSessions().some(s => (s.title || s.name) === rawChat || s.username === rawChat);
    const platSlot = isQ ? "qq" : "wechat";
    rawEff = (S.sessionEfforts && S.sessionEfforts[sessionKey])
      || (S.moduleEfforts && S.moduleEfforts.profile)
      || (rawChat && S.sessionEfforts && S.sessionEfforts["copilot::" + rawChat])
      || (S.moduleEfforts && S.moduleEfforts[platSlot])
      || "";
  } else {
    rawEff = (S.sessionEfforts && S.sessionEfforts[sessionKey]) || (S.moduleEfforts && S.moduleEfforts[slot]) || "";
  }
  if (!rawEff) {
    rawEff = impliedEffort || (S.moduleEfforts && S.moduleEfforts.__global__) || baseEntry.defaultEffort || effList[0] || "";
  }
  const activeEffort = effList.includes(rawEff) ? rawEff : (effList.includes(baseEntry.defaultEffort) ? baseEntry.defaultEffort : effList[0]);
  const emap = baseEntry.effortModelMap || {};
  let effectiveModel = baseEntry.model || "";
  if (emap && emap[activeEffort]) {
    effectiveModel = emap[activeEffort];
  } else if (activeEffort && effectiveModel && !effectiveModel.includes("@effort=")) {
    effectiveModel = `${effectiveModel}@effort=${activeEffort}`;
  }
  return {
    ...baseEntry,
    baseModel: baseEntry.model || "",
    model: effectiveModel,
    activeEffort
  };
}

function getSessionModelEntry(sessionKey) {
  const key = sessionKey || currentSessionKey();
  const inline = (S.modelCatalog && S.modelCatalog.inlineModels) || [];
  const slot = inferModuleSlotFromSessionKey(key);
  let chosenId = "";
  if (key.startsWith("module::")) {
    const mSlot = key.slice(8);
    chosenId = (S.moduleModels && S.moduleModels[mSlot]) || "";
  } else if (key === "__global__") {
    chosenId = (S.moduleModels && S.moduleModels.__global__) || S.sessionModels["__global__"] || "";
  } else if (key.startsWith("profile::")) {
    const rawChat = key.slice(9).split("::")[0];
    const isQ = /^\[QQ\]/i.test(rawChat) || qqSessions().some(s => (s.title || s.name) === rawChat || s.username === rawChat);
    const platSlot = isQ ? "qq" : "wechat";
    chosenId = (S.sessionModels && S.sessionModels[key])
      || (S.moduleModels && S.moduleModels.profile)
      || (rawChat && S.sessionModels && S.sessionModels["copilot::" + rawChat])
      || (S.moduleModels && S.moduleModels[platSlot])
      || "";
  } else {
    chosenId = (S.sessionModels && S.sessionModels[key]) || (S.moduleModels && S.moduleModels[slot]) || "";
  }
  if (!chosenId) {
    chosenId = (S.moduleModels && S.moduleModels.__global__)
      || (S.sessionModels && S.sessionModels["__global__"])
      || (S.modelCatalog && S.modelCatalog.recommendedId)
      || "";
  }
  const { hit, impliedEffort } = matchCatalogModelAndImpliedEffort(chosenId, inline);
  if (hit) return decorateEntryWithEffort(hit, key, slot, impliedEffort);
  // 若该会话旧缓存的模型 ID 已不在最新拉取的真实模型目录中，透明回退至当前模块默认模型或首个已就绪真实模型
  const slotFallbackId = (S.moduleModels && S.moduleModels[slot]) || (S.moduleModels && S.moduleModels.__global__) || "";
  if (slotFallbackId && slotFallbackId !== chosenId) {
    const fb = matchCatalogModelAndImpliedEffort(slotFallbackId, inline);
    if (fb.hit) return decorateEntryWithEffort(fb.hit, key, slot, fb.impliedEffort);
  }
  const firstReady = inline.find(x => x.ready);
  if (firstReady) return decorateEntryWithEffort(firstReady, key, slot, "");
  if (inline.length) return decorateEntryWithEffort(inline[0], key, slot, "");
  return { id: "", engine: "", model: "", name: "未配置模型", icon: "gemini", mode: "none", tierLabel: "", ready: false, efforts: [], activeEffort: "" };
}

async function syncModuleModelsToServer(replaceAll = false) {
  const inline = (S.modelCatalog && S.modelCatalog.inlineModels) || [];
  const payload = {};
  Object.entries(S.moduleModels || {}).forEach(([slot, mid]) => {
    if (!mid) return;
    const resolved = getSessionModelEntry(slot === "__global__" ? "__global__" : `module::${slot}`);
    const { hit } = matchCatalogModelAndImpliedEffort(mid, inline);
    if (hit) {
      const eff = resolved.activeEffort || "";
      const emap = hit.effortModelMap || {};
      const realMod = (emap && eff && emap[eff]) ? emap[eff] : (hit.model || "");
      payload[slot] = { id: hit.id, engine: hit.engine || "", model: realMod, name: hit.name || "", effort: eff };
    } else {
      payload[slot] = { id: String(mid), engine: "", model: "", name: "", effort: (S.moduleEfforts && S.moduleEfforts[slot]) || "" };
    }
  });
  try {
    await fetch("http://127.0.0.1:18791/module_models", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ replaceAll, moduleModels: payload })
    });
  } catch (_) {}
}

async function loadModuleModelsFromServer() {
  try {
    const resp = await fetch("http://127.0.0.1:18791/module_models");
    const data = await resp.json();
    if (data && data.ok && data.moduleModels && typeof data.moduleModels === "object") {
      let changed = false;
      Object.entries(data.moduleModels).forEach(([slot, obj]) => {
        const id = (obj && typeof obj === "object") ? obj.id : String(obj || "");
        const eff = (obj && typeof obj === "object" && obj.effort) ? String(obj.effort) : "";
        if (id && !S.moduleModels[slot]) {
          S.moduleModels[slot] = id;
          changed = true;
        }
        if (eff && (!S.moduleEfforts || !S.moduleEfforts[slot])) {
          if (!S.moduleEfforts) S.moduleEfforts = {};
          S.moduleEfforts[slot] = eff;
          changed = true;
        }
      });
      if (changed && !UI.isComposing) render();
    }
  } catch (_) {}
}

function setSessionEffort(sessionKey, effortLevel) {
  const key = sessionKey || currentSessionKey();
  const eff = String(effortLevel || "").toLowerCase();
  if (!eff) return;
  if (!S.moduleEfforts) S.moduleEfforts = {};
  if (!S.sessionEfforts) S.sessionEfforts = {};
  if (key.startsWith("module::")) {
    const mSlot = key.slice(8);
    S.moduleEfforts[mSlot] = eff;
    Object.keys(S.sessionEfforts || {}).forEach(sk => {
      if (sk !== "__global__" && inferModuleSlotFromSessionKey(sk) === mSlot) delete S.sessionEfforts[sk];
    });
  } else if (key === "__global__") {
    S.moduleEfforts.__global__ = eff;
    S.sessionEfforts["__global__"] = eff;
  } else {
    const slot = inferModuleSlotFromSessionKey(key);
    S.sessionEfforts[key] = eff;
    if (slot && slot !== "__global__") S.moduleEfforts[slot] = eff;
  }
  persistThreads();
  syncModuleModelsToServer(false);
  const meta = getEffortMeta(eff);
  showToast(`思考强度已切换为：${meta.title}（${meta.desc}）`);
  render();
}

function setModuleModel(slot, entry, opts = {}) {
  if (!slot || !entry || !entry.id) return;
  if (!S.moduleModels) S.moduleModels = {};
  S.moduleModels[slot] = entry.id;
  if (opts.clearSessionOverrides) {
    Object.keys(S.sessionModels || {}).forEach(sk => {
      if (sk !== "__global__" && inferModuleSlotFromSessionKey(sk) === slot) {
        delete S.sessionModels[sk];
      }
    });
  }
  persistThreads();
  syncModuleModelsToServer(false);
  if (!opts.silent) {
    showToast(`「${getModuleSlotLabel(slot)}」记忆模型已设为：${entry.name}`);
  }
  render();
}

function setAllModulesModel(entry) {
  if (!entry || !entry.id) return;
  if (!S.moduleModels) S.moduleModels = {};
  MODULE_MODEL_DEFS.forEach(d => { S.moduleModels[d.key] = entry.id; });
  S.moduleModels.__global__ = entry.id;
  S.sessionModels = { "__global__": entry.id };
  persistThreads();
  syncModuleModelsToServer(true);
  showToast(`已将全工作台 7 大模块统一调度为：${entry.name}`);
  render();
}

function setSessionModel(sessionKey, entry) {
  const key = sessionKey || currentSessionKey();
  if (!S.moduleModels) S.moduleModels = {};
  if (key.startsWith("module::")) {
    setModuleModel(key.slice(8), entry, { clearSessionOverrides: true });
    return;
  }
  if (key === "__global__") {
    S.moduleModels.__global__ = entry.id;
    S.sessionModels["__global__"] = entry.id;
    persistThreads();
    syncModuleModelsToServer(false);
    showToast(`默认兜底模型已设为：${entry.name}`);
    render();
    return;
  }
  const slot = inferModuleSlotFromSessionKey(key);
  S.sessionModels[key] = entry.id;
  if (slot && slot !== "__global__") {
    S.moduleModels[slot] = entry.id;
  }
  persistThreads();
  syncModuleModelsToServer(false);
  showToast(`已记住「${getModuleSlotLabel(slot)}」模型：${entry.name}（不影响其他模块）`);
  render();
}

function classifyModelCategory(m) {
  if (!m) return "oauth";
  if (m.category === "oauth" || m.category === "api" || m.category === "gateway") return m.category;
  if (m.mode === "cli") return "oauth";
  if (m.mode === "gateway" || String(m.engine || "").startsWith("ccswitch::")) return "gateway";
  return "api";
}

function buildEffortPickerAnchor(sessionKey, curEntry, placement = "down", compact = false) {
  const effs = Array.isArray(curEntry && curEntry.efforts) ? curEntry.efforts : [];
  if (!effs.length) return null;
  const activeEff = curEntry.activeEffort || curEntry.defaultEffort || effs[0];
  const meta = getEffortMeta(activeEff);
  const popOpen = UI.showEffortMenu === sessionKey;

  const btn = el("button", {
    className: "effort-pill",
    style: compact ? { padding: "4px 7px", fontSize: "11px", height: "30px" } : {},
    title: `当前思考强度：${meta.title}（${meta.desc}）· 点击切换`,
    onClick: (e) => {
      e.stopPropagation();
      UI.showModelMenu = false;
      UI.showEffortMenu = popOpen ? false : sessionKey;
      render();
    }
  }, [
    el("span", { style: { opacity: 0.72, fontSize: compact ? "10.5px" : "11px" }, text: compact ? "思考:" : "思考强度:" }),
    el("span", { style: { color: "var(--accent)", fontWeight: "700" }, text: meta.short }),
    el("span", { style: { fontSize: "9.5px", opacity: 0.58 }, text: placement === "up" ? "▴" : "▾" })
  ]);

  if (!popOpen) return el("div", { className: "model-picker-anchor" }, [btn]);

  const pop = el("div", {
    className: `effort-popover${placement === "up" ? " open-up" : ""}`,
    onClick: e => e.stopPropagation()
  }, [
    el("div", { style: { padding: "4px 8px 5px 8px", fontSize: "11px", fontWeight: "700", color: "var(--fg-muted)", borderBottom: "1px solid var(--border)", marginBottom: "2px" }, text: "选择思考强度 (Thinking Effort)" }),
    ...effs.map(lv => {
      const m = getEffortMeta(lv);
      const isAct = lv === activeEff;
      return el("button", {
        className: `effort-popover-item${isAct ? " active" : ""}`,
        onClick: (e) => {
          e.stopPropagation();
          UI.showEffortMenu = false;
          setSessionEffort(sessionKey, lv);
        }
      }, [
        el("div", { style: { display: "flex", flexDirection: "column", gap: "1px" } }, [
          el("span", { style: { fontSize: "12px", fontWeight: "700" }, text: m.title }),
          el("span", { style: { fontSize: "10.5px", color: "var(--fg-muted)" }, text: m.desc })
        ]),
        isAct ? el("span", { style: { fontSize: "11.5px", fontWeight: "700", color: "var(--accent)" }, text: "✓" }) : null
      ]);
    })
  ]);

  return el("div", { className: "model-picker-anchor" }, [btn, pop]);
}

function buildModelPickerControl(sessionKey, placement = "down", compact = false) {
  const key = sessionKey || currentSessionKey();
  const cur = getSessionModelEntry(key);
  const menuOpen = UI.showModelMenu === key;
  const effortNode = buildEffortPickerAnchor(key, cur, placement, compact);

  const pill = el("button", {
    className: "model-pill",
    style: compact ? { padding: "4px 8px", fontSize: "11.5px", height: "30px" } : {},
    title: `当前模型：${cur.name}${cur.activeEffort ? ` · 思考强度: ${getEffortMeta(cur.activeEffort).title}` : ""}（点击切换）`,
    onClick: (e) => {
      e.stopPropagation();
      UI.showEffortMenu = false;
      if (!menuOpen) {
        UI.modelMenuTab = classifyModelCategory(cur);
        UI.modelMenuProvider = cur.provider || "";
      }
      UI.showModelMenu = menuOpen ? false : key;
      render();
    }
  }, [
    modelIconNode(cur.icon || "gemini", compact ? 14 : 16),
    el("span", { style: { maxWidth: compact ? "108px" : "136px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: cur.name }),
    el("span", { style: { fontSize: "10px", opacity: 0.6 }, text: placement === "up" ? "▴" : "▾" })
  ]);

  if (!menuOpen) return effortNode ? [el("div", { className: "model-picker-anchor" }, [pill]), effortNode] : [el("div", { className: "model-picker-anchor" }, [pill])];

  const cat = S.modelCatalog || { inlineModels: [] };
  const inlines = (cat.inlineModels || []).filter(m => classifyModelCategory(m) !== "gateway");
  const oauthModels = inlines.filter(m => classifyModelCategory(m) === "oauth");
  const apiModels = inlines.filter(m => classifyModelCategory(m) === "api");

  if (!["oauth", "api"].includes(UI.modelMenuTab)) {
    UI.modelMenuTab = oauthModels.length ? "oauth" : "api";
  }
  const q = String(UI.modelMenuSearch || "").trim().toLowerCase();

  const searchBox = el("input", {
    id: "model-picker-search",
    className: "field-input",
    placeholder: "搜索模型名称、渠道或供应商...",
    value: UI.modelMenuSearch,
    style: { width: "100%", padding: "7px 11px", fontSize: "12.5px", boxSizing: "border-box" },
    onClick: e => e.stopPropagation(),
    onCompositionstart: () => { UI.isComposing = true; },
    onCompositionend: e => { UI.isComposing = false; UI.modelMenuSearch = e.target.value; render(); },
    onInput: e => { UI.modelMenuSearch = e.target.value; if (!UI.isComposing && !e.isComposing) render(); }
  });
  searchBox.value = UI.modelMenuSearch;

  const primaryTabs = el("div", { className: "model-menu-tabs" }, [
    { k: "oauth", t: `官方账号 CLI (${oauthModels.length})` },
    { k: "api", t: `应汐云 API (${apiModels.length})` }
  ].map(tb => el("button", {
    className: `model-menu-tab${UI.modelMenuTab === tb.k ? " active" : ""}`,
    text: tb.t,
    onClick: (e) => {
      e.stopPropagation();
      UI.modelMenuTab = tb.k;
      UI.modelMenuProvider = "";
      render();
    }
  })));

  let tabPool = UI.modelMenuTab === "oauth" ? oauthModels : apiModels;
  if (q) {
    const tabHits = tabPool.filter(opt => `${opt.name || ""} ${opt.provider || ""} ${opt.model || ""} ${opt.desc || ""}`.toLowerCase().includes(q));
    tabPool = tabHits.length ? tabHits : inlines.filter(opt => `${opt.name || ""} ${opt.provider || ""} ${opt.model || ""} ${opt.desc || ""}`.toLowerCase().includes(q));
  }

  // Group by provider for Left Secondary Sidebar (supporting parent app group boxes like CC Switch / Codex++)
  const provMap = new Map();
  tabPool.forEach(opt => {
    const pKey = opt.provider || "其他渠道";
    if (!provMap.has(pKey)) {
      provMap.set(pKey, {
        name: pKey,
        groupName: opt.providerGroup || "",
        branchLabel: opt.providerBranch || pKey,
        subLabel: opt.providerSub || "",
        icon: opt.icon || "openai",
        items: []
      });
    }
    provMap.get(pKey).items.push(opt);
  });
  const provList = Array.from(provMap.values());

  // Determine selected secondary provider (default to first provider so large lists never pile up!)
  let activeProv = UI.modelMenuProvider || "";
  if (activeProv && activeProv !== "__all__" && !provMap.has(activeProv)) {
    activeProv = "";
  }
  if (!activeProv) {
    activeProv = provList.length ? provList[0].name : "";
  }

  const renderProvBtn = (pv) => el("button", {
    className: `model-menu-prov-btn${activeProv === pv.name ? " active" : ""}`,
    title: pv.name,
    onClick: e => { e.stopPropagation(); UI.modelMenuProvider = pv.name; render(); }
  }, [
    modelIconNode(pv.icon, 16),
    el("div", { style: { flex: 1, minWidth: 0 } }, [
      el("div", { style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: pv.branchLabel }),
      pv.subLabel ? el("div", { className: "model-menu-prov-sub", text: pv.subLabel }) : null
    ]),
    el("span", { className: "model-menu-prov-cnt", text: String(pv.items.length) })
  ]);

  const leftItems = [];
  if (provList.length > 1) {
    leftItems.push(el("button", {
      className: `model-menu-prov-btn${activeProv === "__all__" ? " active" : ""}`,
      onClick: e => { e.stopPropagation(); UI.modelMenuProvider = "__all__"; render(); }
    }, [
      uiSvgNode("layers", 14),
      el("span", { style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: "全部渠道" }),
      el("span", { className: "model-menu-prov-cnt", text: String(tabPool.length) })
    ]));
  }

  const hasGroupedApps = provList.some(pv => pv.groupName);
  if (hasGroupedApps) {
    const appBoxes = new Map();
    provList.forEach(pv => {
      const gName = pv.groupName || "其他渠道";
      if (!appBoxes.has(gName)) appBoxes.set(gName, []);
      appBoxes.get(gName).push(pv);
    });
    appBoxes.forEach((branches, gName) => {
      const totalCnt = branches.reduce((s, b) => s + b.items.length, 0);
      leftItems.push(el("div", { className: "model-menu-group-box" }, [
        el("div", { className: "model-menu-group-title" }, [
          el("span", { text: gName }),
          el("span", { style: { fontSize: "10px", opacity: 0.75 }, text: `${totalCnt}` })
        ]),
        ...branches.map(renderProvBtn)
      ]));
    });
  } else {
    provList.forEach(pv => leftItems.push(renderProvBtn(pv)));
  }

  const leftCol = el("div", { className: "model-menu-left" },
    leftItems.length
      ? leftItems
      : [el("div", { style: { padding: "16px 8px", fontSize: "11.5px", color: "var(--fg-muted)", textAlign: "center" }, text: "暂无渠道" })]
  );

  const visibleModels = activeProv === "__all__"
    ? tabPool
    : (provMap.get(activeProv)?.items || []);

  const rightNodes = [];
  if (!visibleModels.length) {
    const emptyHint = q
      ? `未找到匹配「${UI.modelMenuSearch}」的模型`
      : (UI.modelMenuTab === "api" ? "尚未接入应汐云中转 API Key，点左下角前往配置" : "尚未登录官方 CLI 账号，点左下角一键浏览器登录");
    rightNodes.push(el("div", { style: { padding: "36px 14px", textAlign: "center", fontSize: "12.5px", color: "var(--fg-muted)" }, text: emptyHint }));
  } else {
    rightNodes.push(el("div", { className: "model-group-hdr", style: { padding: "2px 6px 4px 6px" } }, [
      el("span", { text: activeProv === "__all__" ? `当前分类全部模型` : activeProv }),
      el("span", { text: `${visibleModels.length} 个模型` })
    ]));

    const renderSingleModelOpt = (opt) => {
      const isCur = opt.id === cur.id;
      const optEffCnt = Array.isArray(opt.efforts) ? opt.efforts.length : 0;
      return el("button", {
        className: `model-opt${isCur ? " active" : ""}`,
        onClick: () => {
          UI.modelMenuSearch = "";
          setSessionModel(key, opt);
          if (!optEffCnt) {
            UI.showModelMenu = false;
            render();
          }
        }
      }, [
        modelIconNode(opt.icon || "gemini", 18),
        el("div", { style: { flex: 1, minWidth: 0 } }, [
          el("div", { className: "model-opt-name", style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: opt.name }),
          el("div", { className: "model-opt-desc", style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: opt.desc || opt.provider })
        ]),
        el("span", { className: `model-status-tag${opt.ready ? "" : " warn"}`, text: isCur ? "✓ 当前" : (opt.ready ? "可用" : opt.status) })
      ]);
    };

    // 按模型家族（Gemini / Claude / GPT / DeepSeek 等）分装入仿 CC Switch 的底栏托盘容器：左上角标题，下方具体模型
    const famMap = new Map();
    visibleModels.forEach(opt => {
      const fm = inferModelFamilyGroup(opt);
      if (!famMap.has(fm.key)) famMap.set(fm.key, { ...fm, items: [] });
      famMap.get(fm.key).items.push(opt);
    });
    const famGroups = Array.from(famMap.values());
    if (famGroups.length >= 2) {
      famGroups.forEach(fg => {
        rightNodes.push(el("div", { className: "model-family-tray" }, [
          el("div", { className: "model-family-tray-hdr" }, [
            el("div", { style: { display: "inline-flex", alignItems: "center", gap: "6px" } }, [
              modelIconNode(fg.icon, 14),
              el("span", { text: fg.title })
            ]),
            el("span", { className: "model-menu-prov-cnt", text: `${fg.items.length}` })
          ]),
          ...fg.items.map(renderSingleModelOpt)
        ]));
      });
    } else {
      visibleModels.forEach(opt => rightNodes.push(renderSingleModelOpt(opt)));
    }
  }
  const rightCol = el("div", { className: "model-menu-right" }, rightNodes);

  // 下方思考强度选择栏（仿 Codex / Antigravity / Claude Code：选中支持多档推理的模型时直接在面板下方切换思考强度）
  const curEffs = Array.isArray(cur.efforts) ? cur.efforts : [];
  const curActiveEff = cur.activeEffort || cur.defaultEffort || (curEffs[0] || "");
  const effortBar = curEffs.length ? el("div", { className: "model-effort-bar" }, [
    el("div", { style: { display: "flex", alignItems: "center", gap: "6px", minWidth: 0 } }, [
      el("span", { style: { fontSize: "12px", fontWeight: "700", color: "var(--fg)" }, text: "思考强度" }),
      el("span", { style: { fontSize: "11px", color: "var(--fg-muted)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, text: `· ${getEffortMeta(curActiveEff).desc}` })
    ]),
    el("div", { className: "model-effort-seg" }, curEffs.map(lv => {
      const em = getEffortMeta(lv);
      const isAct = lv === curActiveEff;
      return el("button", {
        className: `model-effort-seg-btn${isAct ? " active" : ""}`,
        title: `${em.title}：${em.desc}`,
        text: em.short,
        onClick: (e) => {
          e.stopPropagation();
          setSessionEffort(key, lv);
        }
      });
    }))
  ]) : null;

  const footer = el("div", { style: { padding: "8px 10px", borderTop: "1px solid var(--border)", display: "flex", justifyContent: "space-between", alignItems: "center", gap: "6px", background: "var(--bg-card)" } }, [
    el("div", { style: { display: "flex", gap: "5px" } }, [
      el("button", {
        className: "btn btn-xs btn-soft",
        text: "模块统一调度",
        title: "集中配置与记忆各模块（AI助理/四象限/简报/微信/QQ/档案/任务）的模型",
        onClick: () => {
          UI.showModelMenu = false;
          UI.module = "settings";
          UI.settingsTab = "models";
          UI.modelSubTab = "dispatch";
          render();
        }
      }),
      el("button", {
        className: "btn btn-xs",
        text: "渠道管理",
        onClick: () => {
          UI.showModelMenu = false;
          UI.module = "settings";
          UI.settingsTab = "models";
          UI.modelSubTab = UI.modelMenuTab || "oauth";
          render();
        }
      })
    ]),
    el("button", {
      className: "btn btn-xs",
      text: "刷新列表",
      onClick: () => { post("refreshModelCatalog"); }
    })
  ]);

  const dropdown = el("div", { className: `model-menu${placement === "up" ? " open-up" : ""}`, onClick: e => e.stopPropagation() }, [
    el("div", { style: { padding: "10px 10px 4px 10px" } }, [searchBox]),
    primaryTabs,
    el("div", { className: "model-menu-split" }, [leftCol, rightCol]),
    effortBar,
    footer
  ]);
  return effortNode ? [el("div", { className: "model-picker-anchor" }, [pill, dropdown]), effortNode] : [el("div", { className: "model-picker-anchor" }, [pill, dropdown])];
}

function getActiveModelMeta() {
  const bg = (S.cfg.bgAiEngine || "auto").toLowerCase();
  return MODELS.find(m => m.id === bg) || MODELS[3];
}

function modelIconNode(iconKey, size = 20) {
  const wrap = document.createElement("span");
  wrap.className = "model-svg";
  wrap.style.width = size + "px";
  wrap.style.height = size + "px";
  wrap.innerHTML = MODEL_SVGS[iconKey] || MODEL_SVGS.gemini;
  return wrap;
}

const bridge = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.bridge;
function applyTodosPayload(data) {
  if (!data || !data.ok || data.unchanged) return false;
  if (data.lists && typeof data.lists === "object") S.lists = data.lists;
  if (Array.isArray(data.done)) S.done = data.done;
  if (typeof data.mtime === "number") S.todosMtime = data.mtime;
  if (data.updated) S.updated = data.updated;
  return true;
}

function isLiveMiniAppIframeActive() {
  return !!(UI.module === "assistant" && document.querySelector(".miniapp-iframe"));
}

function isFocusedReadingActive() {
  return !!(
    UI.fullscreenDoc
    || document.getElementById("floating-artifact-preview-modal")
    || S.drawerBriefing
    || UI.profilePropsModal
    || UI.attachAuthModal
  );
}

function isUserScrolledReadingInChat() {
  if (UI.module !== "wechat" && UI.module !== "qq") return false;
  try {
    const sel = window.getSelection && window.getSelection().toString();
    if (sel && sel.trim().length > 0) return true;
    const cv = document.getElementById("wx-chat-canvas");
    if (cv && cv.scrollHeight - cv.scrollTop - cv.clientHeight > 80) return true;
    const cs = document.getElementById("copilot-stream");
    if (cs && cs.scrollHeight - cs.scrollTop - cs.clientHeight > 80) return true;
  } catch (_) {}
  return false;
}

function deferBackgroundRender() {
  UI._deferredBgRender = true;
  updateTopNavBadgesInPlace();
}

function flushDeferredBgRender() {
  if (UI._deferredBgRender && !isFocusedReadingActive() && !UI.isComposing) {
    UI._deferredBgRender = false;
    render();
  }
}

function updateTopNavBadgesInPlace() {
  try {
    const wxUnread = (S.wxSessions || []).reduce((acc, s) => {
      const isQ = String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(String(s.title || ""));
      return isQ ? acc : acc + (Number(s.unread) || 0);
    }, 0);
    const qqUnread = (S.wxSessions || []).reduce((acc, s) => {
      const isQ = String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(String(s.title || ""));
      return isQ ? acc + (Number(s.unread) || 0) : acc;
    }, 0);
    const todoCnt = Object.values(S.lists || {}).reduce((acc, arr) => acc + (Array.isArray(arr) ? arr.length : 0), 0);
    document.querySelectorAll(".top-nav-btn").forEach(btn => {
      const txt = btn.textContent || "";
      const badge = btn.querySelector(".nav-badge");
      if (!badge) return;
      if (txt.includes("四象限")) badge.textContent = String(todoCnt);
      else if (txt.includes("微信")) badge.textContent = String(wxUnread || (S.wxSessions || []).filter(s => !(String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(String(s.title || "")))).length);
      else if (txt.includes("QQ")) badge.textContent = String(qqUnread || (S.wxSessions || []).filter(s => (String(s.username || "").startsWith("qq_") || /^\[QQ\]/i.test(String(s.title || "")))).length);
    });
  } catch (_) {}
}

let _todoPollInFlight = false;
async function pollTodosFromVault(force = false) {
  if (_todoPollInFlight) return;
  _todoPollInFlight = true;
  try {
    const sm = force ? 0 : (S.todosMtime || 0);
    const resp = await fetch(`http://127.0.0.1:18791/todos/fetch?since_mtime=${encodeURIComponent(String(sm))}`);
    const data = await resp.json();
    if (applyTodosPayload(data)) {
      if (isLiveMiniAppIframeActive() || isFocusedReadingActive() || UI.isComposing || (UI.module !== "todos" && UI.module !== "assistant")) {
        deferBackgroundRender();
      } else {
        render();
      }
    }
  } catch (_) {
  } finally {
    _todoPollInFlight = false;
  }
}

async function runTodoActionHttp(payload) {
  try {
    const resp = await fetch("http://127.0.0.1:18791/todos/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload || {})
    });
    const data = await resp.json();
    if (data && data.ok) {
      applyTodosPayload(data);
      if (payload && payload.toast) showToast(payload.toast);
      render();
      return;
    }
    showToast(`操作失败：${(data && data.error) || "未知错误"}`);
  } catch (_) {
    // Fallback to Swift bridge only if local HTTP server is offline
    if (bridge) bridge.postMessage({ action: "todoAction", ...(payload || {}) });
  }
}

function post(action, payload = {}) {
  if (action === "todoAction") {
    runTodoActionHttp(payload);
    return;
  }
  if (bridge) bridge.postMessage({ action, ...payload });
}

function b64utf8(str) {
  const bytes = new TextEncoder().encode(String(str || ""));
  let bin = "";
  bytes.forEach(b => bin += String.fromCharCode(b));
  return btoa(bin);
}

const QUADS = [
  { key: "重要紧急", label: "重要紧急", icon: "", cls: "q1", pill: "pill-q1" },
  { key: "重要不紧急", label: "重要不紧急", icon: "", cls: "q2", pill: "pill-q2" },
  { key: "紧急不重要", label: "紧急不重要", icon: "", cls: "q3", pill: "pill-q3" },
  { key: "不重要不紧急", label: "不重要不紧急", icon: "", cls: "q4", pill: "pill-q4" },
  { key: "灵感池", label: "灵感池", icon: "svg:bulb", cls: "q5", pill: "pill-q5" },
];
const QUAD_MAP = Object.fromEntries(QUADS.map(q => [q.key, q]));

const S = {
  cfg: { defaultAi: "antigravity", bgAiEngine: "auto", vaultName: "应汐记忆库" },
  local: { theme: "light", newList: "重要紧急", alwaysOnTop: false },
  lists: { "重要紧急": [], "重要不紧急": [], "紧急不重要": [], "不重要不紧急": [], "灵感池": [] },
  doneItems: [],
  wxChatCount: 0,
  wxMsgCount: 0,
  wxSessions: [],
  wxAvatars: {},
  wxEmojis: {},
  vaultNotes: [],
  mainlines: [],
  todosMtime: 0,
  wxNeedsFda: false,
  lastWxSyncTime: "",
  wxHits: null,
  wxTimeline: { chatName: "", messages: [] },
  briefing: { id: "", md: "", snaps: [] },
  briefingCache: {},        // { [snapId]: markdownText } — 已拉取的历史简报缓存，切换秒开
  briefingDigest: { totalBriefings: 0, unreadCount: 0, tiles: [], resources: [], followups: [], unreadMerge: { count: 0, dates: [], highlights: [], resources: [], followups: [] } },
  modelCatalog: { inlineModels: [], desktopApps: [], recommendedId: "" },
  moduleModels: {},         // { [moduleKey]: modelEntryId } — 7大功能模块各自独立的持久化记忆模型
  sessionModels: {},        // { [sessionKey]: modelEntryId }
  moduleEfforts: {},        // { [moduleKey]: "low"|"medium"|"high"|"xhigh"|"max" }
  sessionEfforts: {},       // { [sessionKey]: "low"|"medium"|"high"|"xhigh"|"max" }
  agentModels: {},          // { [appId]: realModelId } — 每个本机 Agent 绑定的具体模型
  drawerBriefing: null,     // { mode: "single"|"unreadMerge", id, md }
  // Cherry Studio style multi-topic store (persisted in chat_threads.json)
  topicsMeta: [],           // [{id, title, updated}]
  chatThreads: {},          // { [topicId]: [{id, role, text, cards, time}] }
  autoStartEnabled: false,
  isSyncingChat: false,
  isGeneratingBriefing: false,
  isChatThinking: false,
  activeStreamCtrl: null,
  activeStreamMeta: null,   // { threadKey, msgId, reqId, aborted }
  activeStreams: {},        // { [threadKey]: { threadKey, msgId, reqId, ctrl, aborted, startedAt, title, chatName, module } }
  abortedReqIds: new Set(),
  personProfiles: {},
  groupMembersCache: {},   // { [chatName]: { loading, hasGroupCard, totalMsgs, members: [] } }
  profileLoadingKey: "",
  profileUpdatingMap: {},  // { [cacheKey]: { title, startedAt } } — 后台并发安全，切页面绝不中断！
  taskCenter: {
    paused: false,
    concurrency: 2,
    running: [],
    queued: [],
    history: [],
    stats: { runningCount: 0, queuedCount: 0, doneToday: 0, skippedToday: 0, failedToday: 0 },
    eventSeq: 0,
    policy: null,
    candidatesKey: "",
    candidatesLoading: false,
    candidates: [],
    candidatesSummary: {}
  },
  briefingConfig: null,
  briefingPresetDomains: [],
  topicWidgets: {},         // { [topicId]: { loading, refreshing, exists, manifest, state, missingSecrets, secrets, templates, lastRefreshMs } }
};

const UI = {
  module: "assistant",      // assistant | todos | wechat | qq | tasks | settings
  tasksTab: "queue",        // "queue" | "batch" | "policy" | "rules"
  brfPeriodFilter: "all",   // "all" | "daily" | "weekly"
  briefingConfigModal: null,// { tab: "prefs"|"sources"|"schedule", srcSearch: "", srcPlat: "all" }
  topicWidgetOpen: {},      // { [topicId]: boolean }
  topicWidgetViewMode: {},  // { [topicId]: "chat" | "split" | "panel" }
  topicWidgetSwapped: {},   // { [topicId]: boolean }
  todosCopilotSwapped: (() => { try { return localStorage.getItem("qw_todos_swapped") === "1"; } catch (_) { return false; } })(),
  upgradingCli: false,
  secretVaultModal: null,   // { topicId, alias, label, kind, host, port, user, keyPath, privateKey, password, endpoint, value }
  batchMode: "groups",      // "groups" | "group_members" | "private"
  batchPlatform: "all",     // "all" | "wechat" | "qq"
  batchStatusFilter: "recommended", // "recommended" | "unbuilt" | "has_new" | "all"
  batchGroupTarget: "",
  batchSearch: "",
  batchForce: false,
  batchLimit: 60,
  batchSelected: {},        // { [candidateKey]: candidateObj }
  rulesFilter: "all",       // "all" | "blacklist" | "whitelist"
  rulesPlatform: "all",
  rulesSearch: "",
  rulesLimit: 60,
  activeTopic: "today",     // "today" | "briefing" | "promises" | custom topicId
  todoFilter: "quadrant",   // "quadrant" | "重要紧急" | ... | "done"
  wxFilter: "all",
  wxSearch: "",
  qqFilter: "all",
  qqSearch: "",
  wxSessionLimit: 22,
  qqSessionLimit: 22,
  wxInChatSearch: "",
  selectedWxChat: "",
  selectedQqChat: "",
  loadingTimelineChat: "",
  copilotOpen: true,
  copilotSwapped: (() => { try { return localStorage.getItem("qw_copilot_swapped") === "1"; } catch (_) { return false; } })(),
  rightPanelTab: "copilot",  // "copilot" | "profile"
  selectedProfileMember: "",
  memberSearch: "",
  showAllMembers: false,
  editingProfileChat: "",
  profileDraft: null,
  showProfileMeta: false,
  copilotDrafts: {},        // { [threadKey]: string } — 每个微信/QQ会话独立隔离副驾驶草稿，绝不串台
  copilotFullScan: false,   // 副驾驶「全库深扫」独立开关（默认关闭，特殊深度分析时一键开启）
  copilotMentionsMap: {},   // { [threadKey]: [{ name, hasCard }] } — 按会话独立隔离 @ 成员引用
  mentionMenu: null,        // { query: "", activeIdx: 0 }
  showModelMenu: false,
  showEffortMenu: false,
  modelMenuTab: "oauth",    // "oauth" | "api" | "gateway"
  modelMenuProvider: "",    // 左侧二级菜单选中的渠道名
  modelMenuSearch: "",
  settingsTab: "models",    // "models" | "sync" | "appearance"
  modelSubTab: "oauth",     // "api" | "oauth" | "gateway" | "agent"
  selectedProviderKey: "custom::new",
  showProvKeyPlain: false,
  oauthLoggingMap: {},      // { [providerId]: true } — 按渠道独立，绝不锁死其他登录按钮
  showOtherQuadsInToday: false,
  brfSubTab: "tiles",       // "tiles" | "resources" | "followups"
  brfRightTab: "archive",   // "archive" | "collab" (每日简报右栏双Tab，不增加第4列)
  selectedBrfId: "",        // 当前左侧展开阅读的简报 ID（空=最新，__unread_merge__=合并未读）
  leftSidebarCollapsed: (() => { try { return localStorage.getItem("qw_left_collapsed") === "1"; } catch (_) { return false; } })(),
  rightPanelWidth: (() => { try { const v = parseInt(localStorage.getItem("qw_right_width") || "410", 10); return (v >= 280 && v <= 760) ? v : 410; } catch (_) { return 410; } })(),
  topicCollabOpen: { today: true, promises: false, todos_copilot: true },
  topicMentions: {},        // { [topicId]: [{ kind, id, label, ... }] }
  topicFullSource: {},      // { [topicId]: boolean } — 开启后溯源读取出处全文
  topicMentionMenu: null,   // { topicId, tab, subTab, query, memberQuery, selectedGroup, anchorMode }
  mentionPanelLastTab: "",
  topicDrafts: {},          // { [topicId]: string }
  ghostIndexMap: {},        // { [areaKey]: number } — 输入栏虚字推荐轮换索引
  armedMention: null,       // { scope, label, start, end } — 两次退格原子删除 @ 引用
  attachAuthModal: null,    // { chatName, cleanName, loading, items, tab }
  authorizedAttachments: {},// { [chatName]: [{ path, name, kind, sizeLabel, mime }] }
  pendingUploads: {},       // { [composerKey]: [{ id, path, name, kind, sizeLabel, mime, dataUrl }] }
  pendingQuotes: {},        // { [composerKey]: [{ id, kind, label, source, text, sender?, time?, chatName? }] }
  draggingPayload: null,    // 当前正在拖拽的跨面板卡片/消息载荷
  latestBrfCollapsed: false,
  resSearch: "",
  resCat: "全部",
  expandedWeeks: {},
  editingTodoId: null,
  editDraft: { name: "", body: "", list: "", due: "" },
  expandedTodoNotes: {},
  expandedWxMsgs: {},
  expandedAiMsgs: {},
  refiningTodoId: "",
  highlightSnippet: "",
  editingMsgKey: null,      // "<threadKey>::<msgIdx>"
  editingMsgText: "",
  composerText: "",
  chatContextInput: "",
  newTodoTitle: "",
  newTodoQuad: "重要紧急",
  dsKeyDraft: "",
  provNameDraft: "",
  provUrlDraft: "",
  provKeyDraft: "",
  provManualDraft: "",
  isComposing: false,
};

let toastTimer = null;
function showToast(msg) {
  if (!msg) return;
  const t = document.getElementById("toast");
  t.textContent = stripPictographs(String(msg));
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
}

function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "className") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k === "html") node.innerHTML = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "style" && typeof v === "object") Object.assign(node.style, v);
    else node.setAttribute(k, v === true ? "" : String(v));
  }
  (Array.isArray(children) ? children : [children]).forEach(ch => {
    if (ch === null || ch === undefined || ch === false) return;
    node.appendChild(typeof ch === "string" ? document.createTextNode(ch) : ch);
  });
  return node;
}

function allActiveTodos() {
  const arr = [];
  for (const q of QUADS) {
    for (const it of (S.lists[q.key] || [])) arr.push({ ...it, list: q.key });
  }
  return arr;
}
function isQqSession(s) {
  return String(s.username || "").startsWith("qq_") || String(s.title || s.name || "").startsWith("[QQ]");
}
function wechatSessions() { return (S.wxSessions || []).filter(s => !isQqSession(s)); }
function qqSessions() { return (S.wxSessions || []).filter(s => isQqSession(s)); }

function persistThreads() {
  post("saveChatThreads", {
    threads: {
      __topicsMeta: S.topicsMeta,
      __moduleModels: S.moduleModels,
      __sessionModels: S.sessionModels,
      __moduleEfforts: S.moduleEfforts,
      __sessionEfforts: S.sessionEfforts,
      __agentModels: S.agentModels,
      ...S.chatThreads
    }
  });
}

function createNewTopic() {
  const id = "topic_" + Date.now();
  const num = S.topicsMeta.length + 1;
  S.topicsMeta.unshift({ id, title: `新对话话题 ${num}`, updated: new Date().toTimeString().slice(0, 5) });
  S.chatThreads[id] = [];
  UI.module = "assistant";
  UI.activeTopic = id;
  persistThreads();
  render();
  setTimeout(() => {
    const ta = document.querySelector(".composer-input");
    if (ta) ta.focus();
  }, 30);
}

function deleteTopic(id) {
  S.topicsMeta = S.topicsMeta.filter(t => t.id !== id);
  delete S.chatThreads[id];
  if (UI.activeTopic === id) UI.activeTopic = "today";
  persistThreads();
  render();
}

function parseBriefingMarkdown(md) {
  if (!md) return { metaLine: "", sections: [] };
  let body = md;
  if (body.startsWith("---")) {
    const idx = body.indexOf("---", 3);
    if (idx > 0) body = body.slice(idx + 3).trim();
  }
  const lines = body.split(/\r?\n/);
  let metaLine = "";
  const sections = [];
  let curSec = null, curItem = null, tableRows = [];
  function flushTable() {
    if (tableRows.length >= 2 && curSec) curSec.tables.push({ headers: tableRows[0], rows: tableRows.slice(2) });
    tableRows = [];
  }
  for (const raw of lines) {
    const ln = raw.trim();
    if (!ln) { flushTable(); continue; }
    if (ln.startsWith("# ")) continue;
    if (ln.startsWith("> ") && !metaLine) { metaLine = ln.slice(2).trim(); continue; }
    if (ln.startsWith("## ")) { flushTable(); curItem = null; curSec = { title: ln.slice(3).trim(), items: [], tables: [], bullets: [] }; sections.push(curSec); continue; }
    if (!curSec) continue;
    if (ln.startsWith("|")) { tableRows.push(ln.replace(/^\|/, "").replace(/\|$/, "").split("|").map(c => c.trim())); continue; }
    else flushTable();
    if (ln.startsWith("### ")) { curItem = { title: ln.slice(4).trim(), lines: [] }; curSec.items.push(curItem); }
    else if (ln.startsWith("- ")) { if (curItem) curItem.lines.push(ln.slice(2).trim()); else curSec.bullets.push(ln.slice(2).trim()); }
    else if (curItem) curItem.lines.push(ln);
    else curSec.bullets.push(ln);
  }
  flushTable();
  return { metaLine, sections };
}

function renderFormattedLine(text) {
  const span = el("span");
  String(text || "").split(/(\*\*[^*]+\*\*|https?:\/\/[^\s)]+)/g).forEach(p => {
    if (!p) return;
    if (p.startsWith("**") && p.endsWith("**")) span.appendChild(el("strong", { text: p.slice(2, -2) }));
    else if (/^https?:\/\//.test(p)) span.appendChild(el("button", { className: "link-btn", text: p, onClick: () => post("openUrl", { url: p }) }));
    else span.appendChild(document.createTextNode(p));
  });
  return span;
}

function addTodoQuick(listName, name, body = "") {
  post("todoAction", {
    cmd: "add",
    args: [b64utf8(listName), b64utf8(name), "", b64utf8(body)],
    toast: `已加入「${listName}」`
  });
}

function addTodoFromChat(listName, chatName, sender, time, fullContent) {
  const cleanLine = String(fullContent || "").replace(/[#*`>\r\n]+/g, " ").replace(/\s+/g, " ").trim();
  const shortTitle = `【${chatName}】${cleanLine.slice(0, 32)}${cleanLine.length > 32 ? "…" : ""}`;
  const metaParts = [`来源会话：${chatName}`];
  if (sender) metaParts.push(`发信人：${sender}`);
  if (time) metaParts.push(`时间：${String(time).slice(0, 16)}`);
  const fullBody = `${metaParts.join(" | ")}\n原消息：${String(fullContent || "").trim()}`;
  addTodoQuick(listName, shortTitle, fullBody);
}

function extractTodoSource(it) {
  const body = String(it.body || "");
  const name = String(it.name || "");
  let chatName = "";
  let snippet = "";

  const mChat = body.match(/来源会话[：:]\s*([^|\n]+)/);
  if (mChat) chatName = mChat[1].trim();
  const mOrig = body.match(/原消息[：:]\s*([\s\S]+)/);
  if (mOrig) snippet = mOrig[1].replace(/\s+/g, " ").trim().slice(0, 24);

  // Smart fallback for existing todos: match against synced WeChat/QQ session titles
  if (!chatName && Array.isArray(S.wxSessions) && S.wxSessions.length) {
    const hay = `${name} ${body}`;
    let best = "";
    for (const s of S.wxSessions) {
      const t = String(s.title || s.name || "").trim();
      if (t.length >= 2 && hay.includes(t) && t.length > best.length) {
        best = t;
      }
    }
    chatName = best;
  }
  return { chatName, snippet };
}

function jumpToSourceChat(chatName, snippet = "") {
  if (!chatName) return;
  const sess = (S.wxSessions || []).find(s => (s.title || s.name) === chatName);
  const isQq = sess ? isQqSession(sess) : chatName.startsWith("[QQ]");
  UI.module = isQq ? "qq" : "wechat";
  UI.wxInChatSearch = "";
  UI.highlightSnippet = snippet || "";
  if (isQq) UI.selectedQqChat = chatName;
  else UI.selectedWxChat = chatName;
  post("loadWxTimeline", { chatName, limit: 120 });
  render();
}

function renderTodoRow(it, opts = {}) {
  const qMeta = QUAD_MAP[it.list] || QUADS[0];
  const isEditing = UI.editingTodoId === it.id;

  const checkBtn = el("button", {
    className: "todo-check",
    title: "勾选完成",
    text: "✓",
    onClick: () => post("todoAction", { cmd: "complete", args: [it.id], toast: `已完成：${it.name.slice(0, 20)}`, reloadDone: true })
  });

  const src = extractTodoSource(it);
  const noteText = String(it.body || "").trim();
  const isLongNote = noteText.length > 75 || noteText.includes("\n");
  const isLongTitle = String(it.name || "").length > 42;
  const canExpand = isLongNote || isLongTitle;
  const isExpanded = !!UI.expandedTodoNotes[it.id];

  const mainChildren = [
    el("div", { className: `todo-title${isExpanded ? " expanded" : ""}`, text: it.name }),
    noteText ? el("div", { className: `todo-note${isLongNote && !isExpanded ? " clamped" : ""}`, text: noteText }) : null,
    canExpand ? el("button", {
      className: "link-btn",
      style: { fontSize: "11.5px", marginTop: "2px", textDecoration: "none" },
      text: isExpanded ? "收起完整内容 ▲" : (isLongNote ? "展开完整原消息 ▼" : "展开完整标题 ▼"),
      onClick: (e) => { e.stopPropagation(); UI.expandedTodoNotes[it.id] = !isExpanded; render(); }
    }) : null,
    el("div", { className: "todo-tags" }, [
      !opts.hideQuadPill ? el("span", { className: `pill ${qMeta.pill}`, text: `${qMeta.label}` }) : null,
      it.due ? el("span", { className: "pill pill-due", text: `${String(it.due).slice(0, 10)}` }) : null,
      it.weekly ? el("span", { className: "pill pill-due", text: `每周 ${it.weekly}` }) : null,
      (() => {
        if (src && src.chatName) {
          const isQqSrc = /^\[QQ\]/i.test(src.chatName) || /qq/i.test(String(it.body || ""));
          const cleanNm = String(src.chatName).replace(/^\[QQ\]\s*/i, "");
          return makeSourceBadge(isQqSrc ? "QQ" : "微信", cleanNm, true);
        }
        if (it.list === "灵感备忘") return makeSourceBadge("灵感", "", true);
        return null;
      })()
    ])
  ];

  if (isEditing) {
    const nameInput = el("input", { className: "field-input", value: UI.editDraft.name, placeholder: "待办标题", onInput: e => { UI.editDraft.name = e.target.value; } });
    const bodyInput = el("input", { className: "field-input", value: UI.editDraft.body, placeholder: "备注 / 来源说明", onInput: e => { UI.editDraft.body = e.target.value; } });
    const quadSel = el("select", { className: "field-input", style: { width: "auto", minWidth: "130px" }, onChange: e => { UI.editDraft.list = e.target.value; } },
      QUADS.map(q => el("option", { value: q.key, text: `${q.label}`, selected: UI.editDraft.list === q.key }))
    );
    const dueInput = el("input", { className: "field-input", type: "date", value: UI.editDraft.due || "", style: { width: "auto" }, onChange: e => { UI.editDraft.due = e.target.value; } });

    mainChildren.push(el("div", { className: "inline-edit-box" }, [
      nameInput, bodyInput,
      el("div", { className: "edit-row" }, [
        quadSel, dueInput,
        el("button", {
          className: "btn btn-primary btn-sm", text: "保存",
          onClick: () => {
            const nn = UI.editDraft.name.trim();
            if (nn && nn !== it.name) post("todoAction", { cmd: "rename", args: [it.id, b64utf8(nn)], toast: "已更新标题" });
            if (UI.editDraft.body !== (it.body || "")) post("todoAction", { cmd: "note", args: [it.id, b64utf8(UI.editDraft.body)], toast: "已更新备注" });
            if (UI.editDraft.list && UI.editDraft.list !== it.list) post("todoAction", { cmd: "move", args: [it.id, UI.editDraft.list], toast: `已移至「${UI.editDraft.list}」` });
            if (UI.editDraft.due !== (it.due ? String(it.due).slice(0, 10) : "")) {
              if (UI.editDraft.due) post("todoAction", { cmd: "due", args: [it.id, UI.editDraft.due], toast: `截止日：${UI.editDraft.due}` });
              else post("todoAction", { cmd: "cleardue", args: [it.id], toast: "已清除截止日" });
            }
            UI.editingTodoId = null; render();
          }
        }),
        el("button", { className: "btn btn-sm", text: "取消", onClick: () => { UI.editingTodoId = null; render(); } }),
        el("button", { className: "btn btn-sm btn-danger", text: "归档", onClick: () => { UI.editingTodoId = null; post("todoAction", { cmd: "abandon", args: [it.id, b64utf8("用户归档")], toast: "已归档移除", reloadDone: true }); } })
      ])
    ]));
  }

  const todoRowNode = el("div", { className: "todo-row" }, [
    checkBtn,
    el("div", { className: "todo-main" }, mainChildren),
    el("div", { className: "todo-actions" }, [
      ((UI.module === "assistant" && UI.activeTopic === "today") || UI.module === "todos") ? el("button", {
        className: "btn btn-xs btn-soft",
        title: "在右侧 AI 副驾驶中引用此待办（自动溯源原聊天上下 15 条 + 档案）",
        text: "讨论",
        onClick: () => openTopicCollabWithRef(UI.module === "todos" ? "todos_copilot" : "today", {
          kind: "todo",
          id: it.id,
          label: it.name,
          list: it.list || "",
          due: it.due ? String(it.due).slice(0, 10) : "",
          note: it.body || "",
          sourceChat: src.chatName || ""
        })
      }) : null,
      src.chatName ? el("button", {
        className: "btn btn-xs btn-soft",
        title: `跳转到「${src.chatName}」查看完整聊天上下文`,
        text: "原聊天",
        onClick: () => jumpToSourceChat(src.chatName, src.snippet)
      }) : null,
      src.chatName ? (() => {
        const isQqSrc = /^\[QQ\]/i.test(src.chatName) || /\[QQ[·:\s]/i.test(String(it.name || it.body || ""));
        const cleanNm = String(src.chatName).replace(/^\[(?:QQ|微信)[·:\-\s]*|\]$/gi, "").replace(/^\[QQ\]\s*/i, "").trim();
        const st = typeof getSourceRuleStatus === "function" ? getSourceRuleStatus(cleanNm) : "normal";
        return el("button", {
          className: `btn btn-xs${st === "exclude" ? " btn-danger" : ""}`,
          title: `屏蔽「${cleanNm}」（后续简报与自动待办均不再采集）并移除本条待办`,
          text: st === "exclude" ? "已屏蔽" : "排除来源",
          onClick: () => {
            if (typeof quickTagSourceRule === "function") {
              quickTagSourceRule(cleanNm, "", isQqSrc ? "qq" : "wechat", "exclude", "group");
            }
            post("todoAction", { cmd: "abandon", args: [it.id, b64utf8(`屏蔽来源：${cleanNm}`)], toast: `已屏蔽「${cleanNm}」并移除该待办`, reloadDone: true });
          }
        });
      })() : null,
      el("button", {
        className: "btn btn-xs",
        title: "将此待办挂载到某条长期主线的汇流支流上（勾选完成自动点亮主线进度）",
        text: "挂主线",
        onClick: (e) => {
          e.stopPropagation();
          if (typeof openMountToMainlineModal === "function") {
            openMountToMainlineModal({
              kind: "todo",
              todoId: it.id,
              title: it.name || "",
              snippet: (it.body || "").slice(0, 180),
              sourceLabel: `四象限·${it.list || ""}`,
              status: "pending"
            });
          }
        }
      }),
      el("button", {
        className: "btn btn-xs",
        title: "让 AI 把这条消息总结成一句清晰可执行的待办标题",
        text: UI.refiningTodoId === it.id ? "提炼中…" : "提炼",
        disabled: UI.refiningTodoId === it.id,
        onClick: () => {
          UI.refiningTodoId = it.id;
          const m = getSessionModelEntry("todos_copilot");
          post("refineTodoTitle", {
            todoId: it.id,
            rawTitle: it.name || "",
            rawBody: it.body || "",
            chatName: src.chatName || "",
            engine: m.engine || "",
            model: m.model || ""
          });
          render();
        }
      }),
      el("button", {
        className: "btn btn-xs", text: isEditing ? "收起" : "编辑",
        onClick: () => {
          if (isEditing) UI.editingTodoId = null;
          else { UI.editingTodoId = it.id; UI.editDraft = { name: it.name || "", body: it.body || "", list: it.list || "重要紧急", due: it.due ? String(it.due).slice(0, 10) : "" }; }
          render();
        }
      }),
      el("button", {
        className: "btn btn-xs btn-soft", text: "已完成",
        onClick: () => post("todoAction", { cmd: "complete", args: [it.id], toast: `已完成：${it.name.slice(0, 20)}`, reloadDone: true })
      })
    ])
  ]);
  return bindCardLongPressDrag(todoRowNode, {
    kind: "todo",
    id: it.id,
    label: it.name,
    list: it.list || "",
    source: `四象限 · ${it.list || "待办"}`,
    text: `${it.name}${noteText ? "\n" + noteText : ""}`
  });
}

function quadrantEmblemNode(size = 20) {
  const wrap = document.createElement("span");
  wrap.className = "model-svg";
  wrap.style.width = size + "px";
  wrap.style.height = size + "px";
  // 2x2 Quadrant Emblem: TL=WeChat(green), BR=QQ(blue) diagonal + TR=Gemini(indigo-violet), BL=Claude(coral) diagonal
  wrap.innerHTML = `<svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
    <rect x="1.2" y="1.2" width="9.8" height="9.8" rx="2.6" fill="#07C160"/>
    <ellipse cx="5.2" cy="5.6" rx="2.5" ry="2.0" fill="#fff"/>
    <ellipse cx="7.4" cy="7.2" rx="1.9" ry="1.5" fill="#fff" opacity="0.92"/>
    <rect x="13" y="1.2" width="9.8" height="9.8" rx="2.6" fill="url(#qGemGrad)"/>
    <path d="M17.9 2.9C18.3 5.1 18.8 5.6 21 6.1C18.8 6.6 18.3 7.1 17.9 9.3C17.4 7.1 16.9 6.6 14.7 6.1C16.9 5.6 17.4 5.1 17.9 2.9Z" fill="#fff"/>
    <rect x="1.2" y="13" width="9.8" height="9.8" rx="2.6" fill="#D97757"/>
    <path d="M6.1 14.8V21M3 17.9H9.2M3.9 15.7L8.3 20.1M8.3 15.7L3.9 20.1" stroke="#fff" stroke-width="1.45" stroke-linecap="round"/>
    <rect x="13" y="13" width="9.8" height="9.8" rx="2.6" fill="#12B7F5"/>
    <circle cx="17.9" cy="16.4" r="1.9" fill="#fff"/>
    <path d="M15.3 20.4C15.5 18.8 16.5 18.1 17.9 18.1C19.3 18.1 20.3 18.8 20.5 20.4" fill="#fff"/>
    <defs><linearGradient id="qGemGrad" x1="13" y1="1.2" x2="22.8" y2="11" gradientUnits="userSpaceOnUse"><stop stop-color="#4285F4"/><stop offset="1" stop-color="#8B5CF6"/></linearGradient></defs>
  </svg>`;
  return wrap;
}

function uiSvgNode(kind, size = 16) {
  const wrap = document.createElement("span");
  wrap.className = "scene-svg";
  wrap.style.width = size + "px";
  wrap.style.height = size + "px";
  const wh = `width="${size}" height="${size}"`;
  const paths = {
    sidebar_open: `<svg ${wh} viewBox="0 0 20 20" fill="none"><rect x="2.2" y="3.2" width="15.6" height="13.6" rx="2.8" stroke="currentColor" stroke-width="1.6"/><path d="M2.2 6c0-1.55 1.25-2.8 2.8-2.8h2.6v13.6H5c-1.55 0-2.8-1.25-2.8-2.8V6Z" fill="currentColor" opacity="0.88"/></svg>`,
    sidebar_closed: `<svg ${wh} viewBox="0 0 20 20" fill="none"><rect x="2.2" y="3.2" width="15.6" height="13.6" rx="2.8" stroke="currentColor" stroke-width="1.6"/><line x1="7.6" y1="3.2" x2="7.6" y2="16.8" stroke="currentColor" stroke-width="1.6"/><path d="M2.2 6c0-1.55 1.25-2.8 2.8-2.8h2.6v13.6H5c-1.55 0-2.8-1.25-2.8-2.8V6Z" fill="currentColor" opacity="0.22"/></svg>`,
    settings: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="2.7"/><path d="M16.2 10a6.2 6.2 0 0 0-.1-1l1.6-1.2-1.5-2.6-1.9.7a6.3 6.3 0 0 0-1.7-1l-.3-2H8.7l-.3 2a6.3 6.3 0 0 0-1.7 1l-1.9-.7-1.5 2.6L4.9 9a6.2 6.2 0 0 0 0 2l-1.6 1.2 1.5 2.6 1.9-.7a6.3 6.3 0 0 0 1.7 1l.3 2h2.6l.3-2a6.3 6.3 0 0 0 1.7-1l1.9.7 1.5-2.6L16.1 11c.1-.3.1-.7.1-1Z"/></svg>`,
    review: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 4.5h12M4 9.5h12M4 14.5h7"/><circle cx="15" cy="14.5" r="2"/></svg>`,
    client: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 14.5V6a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v5.5a2 2 0 0 1-2 2H8l-4.5 2.5Z"/></svg>`,
    promises: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="3.5" width="13" height="13" rx="2.5"/><path d="M7 10.2l2.2 2.2 4.3-4.6"/></svg>`,
    attach: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 9.2l-5.6 5.6a3.2 3.2 0 1 1-4.5-4.5l6.4-6.4a2.1 2.1 0 0 1 3 3l-6.4 6.4a1 1 0 0 1-1.4-1.4l5.2-5.2"/></svg>`,
    obsidian: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2.5L16 7l-2.2 9.5L10 17.5 4.2 13 6.2 5.5 10 2.5Z"/><path d="M10 2.5v15"/></svg>`,
    profile: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="6.8" r="3"/><path d="M4.2 16.5c.8-2.9 3-4.5 5.8-4.5s5 1.6 5.8 4.5"/></svg>`,
    tasks: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M11.2 2.4L4.8 10.6h4.6l-.8 7 6.6-8.2h-4.6l.6-7Z"/></svg>`,
    models: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="5.5" y="5.5" width="9" height="9" rx="2"/><rect x="8.2" y="8.2" width="3.6" height="3.6" rx="0.8"/><path d="M8 2.8v2.7M12 2.8v2.7M8 14.5v2.7M12 14.5v2.7M2.8 8h2.7M2.8 12h2.7M14.5 8h2.7M14.5 12h2.7"/></svg>`,
    sync: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M16.2 8.2A6.5 6.5 0 0 0 4.6 6.1L3.2 7.5"/><path d="M3.2 4.2v3.3h3.3"/><path d="M3.8 11.8a6.5 6.5 0 0 0 11.6 2.1l1.4-1.4"/><path d="M16.8 15.8v-3.3h-3.3"/></svg>`,
    filter: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M3.2 4.5h13.6l-5.2 5.9v4.7l-3.2 1.6v-6.3L3.2 4.5Z"/></svg>`,
    link: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M8.4 11.6a3.5 3.5 0 0 0 5 0l2.2-2.2a3.5 3.5 0 0 0-5-5L9.4 5.6"/><path d="M11.6 8.4a3.5 3.5 0 0 0-5 0L4.4 10.6a3.5 3.5 0 0 0 5 5l1.2-1.2"/></svg>`,
    palette: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><line x1="3.5" y1="6" x2="16.5" y2="6"/><circle cx="7.5" cy="6" r="1.8" fill="var(--bg-card)"/><line x1="3.5" y1="10" x2="16.5" y2="10"/><circle cx="13" cy="10" r="1.8" fill="var(--bg-card)"/><line x1="3.5" y1="14" x2="16.5" y2="14"/><circle cx="8.8" cy="14" r="1.8" fill="var(--bg-card)"/></svg>`,
    queue: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M2.8 10h3.2l2.1-5.2 3.2 10.4 2.2-5.2h3.7"/></svg>`,
    layers: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10 3L2.8 7l7.2 4 7.2-4L10 3Z"/><path d="M2.8 10.4l7.2 4 7.2-4"/><path d="M2.8 13.8l7.2 4 7.2-4"/></svg>`,
    clock: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="6.8"/><path d="M10 6.2v4l2.8 1.6"/></svg>`,
    ban: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="6.8"/><line x1="5.2" y1="5.2" x2="14.8" y2="14.8"/></svg>`,
    flame: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10.4 2.6c.4 2.4-1.2 3.8-1.9 4.7-.9 1.2-1.8 2.4-1.8 4.1a3.8 3.8 0 0 0 7.6 0c0-2.5-1.5-4.3-2.5-5.6-.3 1.1-.9 1.8-1.6 2.1.3-1.8.8-3.5.2-5.3Z"/></svg>`,
    briefing: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="3.2" y="3.5" width="13.6" height="13" rx="2.2"/><path d="M6.2 7.2h7.6M6.2 10.2h7.6M6.2 13.2h4.6"/></svg>`,
    pin: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M7.5 3.5h5l-.8 4.4 2.3 2.3v1.4H6v-1.4l2.3-2.3-.8-4.4Z"/><path d="M10 11.6v5"/></svg>`,
    chat: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M3.8 14.8V6a2.2 2.2 0 0 1 2.2-2.2h8A2.2 2.2 0 0 1 16.2 6v5.2a2.2 2.2 0 0 1-2.2 2.2H7.6L3.8 16.2v-1.4Z"/></svg>`,
    grid: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="3.2" y="3.2" width="5.8" height="5.8" rx="1.4"/><rect x="11" y="3.2" width="5.8" height="5.8" rx="1.4"/><rect x="3.2" y="11" width="5.8" height="5.8" rx="1.4"/><rect x="11" y="11" width="5.8" height="5.8" rx="1.4"/></svg>`,
    bulb: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M7.6 14.2h4.8M8.4 16.6h3.2M6.8 11.8a4.8 4.8 0 1 1 6.4 0c-.6.6-1 1.4-1 2.4H7.8c0-1-.4-1.8-1-2.4Z"/></svg>`,
    check_circle: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="6.8"/><path d="M7 10.2l2.1 2.1 4-4.2"/></svg>`,
    app: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="3.2" y="3.2" width="13.6" height="13.6" rx="3"/><path d="M3.2 7.2h13.6"/><circle cx="5.6" cy="5.2" r=".5" fill="currentColor"/><circle cx="7.6" cy="5.2" r=".5" fill="currentColor"/></svg>`,
    doc: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M5 2.8h6.6L15.2 6.4v10.8H5V2.8Z"/><path d="M11.4 2.8v3.8h3.8M7.6 10.2h4.8M7.6 13.2h4.8"/></svg>`,
    slides: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="2.8" y="3.6" width="14.4" height="9.8" rx="1.8"/><path d="M10 13.4v3.4M7.2 16.8h5.6M6.4 10.4l2.4-2.6 2 1.8 2.8-3"/></svg>`,
    code: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M7 6.2L3.2 10 7 13.8M13 6.2l3.8 3.8-3.8 3.8M11.2 4.6l-2.4 10.8"/></svg>`,
    image: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3.6" width="14" height="12.8" rx="2.2"/><circle cx="7.4" cy="8" r="1.4"/><path d="M3.4 14.6l4.2-3.8 3 2.6 2.4-2 3.6 3.2"/></svg>`,
    video: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="2.8" y="5" width="10.4" height="10" rx="2"/><path d="M13.2 8.6l4-2.2v7.2l-4-2.2"/></svg>`,
    audio: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="7.4" y="2.8" width="5.2" height="9" rx="2.6"/><path d="M4.6 9.8a5.4 5.4 0 0 0 10.8 0M10 15.2v2.2"/></svg>`,
    file: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M5 2.8h6.6L15.2 6.4v10.8H5V2.8Z"/><path d="M11.4 2.8v3.8h3.8"/></svg>`,
    archive: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="2.8" y="3.4" width="14.4" height="3.8" rx="1.2"/><path d="M4 7.2v8.4a1.4 1.4 0 0 0 1.4 1.4h9.2a1.4 1.4 0 0 0 1.4-1.4V7.2M8.2 10.4h3.6"/></svg>`,
    folder: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M2.8 6.2a1.6 1.6 0 0 1 1.6-1.6h3.4l1.8 1.8h6a1.6 1.6 0 0 1 1.6 1.6v6.8a1.6 1.6 0 0 1-1.6 1.6H4.4a1.6 1.6 0 0 1-1.6-1.6V6.2Z"/></svg>`,
    search: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="8.8" cy="8.8" r="5.2"/><path d="M12.6 12.6l4.2 4.2"/></svg>`,
    warn: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10 3.2l7.2 12.6H2.8L10 3.2Z"/><path d="M10 8.2v3.4M10 13.8v.1"/></svg>`,
    star: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2.9l2.2 4.5 4.9.7-3.6 3.5.9 4.9-4.4-2.3-4.4 2.3.9-4.9-3.6-3.5 4.9-.7L10 2.9Z"/></svg>`,
    shield: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2.8l6 2.4v4.4c0 3.8-2.6 6.4-6 7.6-3.4-1.2-6-3.8-6-7.6V5.2l6-2.4Z"/></svg>`,
    lock: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="4.2" y="8.6" width="11.6" height="8.2" rx="2"/><path d="M6.8 8.6V6.4a3.2 3.2 0 0 1 6.4 0v2.2"/></svg>`,
    globe: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="7"/><path d="M3 10h14M10 3c2 2 3 4.4 3 7s-1 5-3 7c-2-2-3-4.4-3-7s1-5 3-7Z"/></svg>`,
    book: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M3.4 4.4c2.4-.8 4.6-.6 6.6.8 2-1.4 4.2-1.6 6.6-.8v11.4c-2.4-.8-4.6-.6-6.6.8-2-1.4-4.2-1.6-6.6-.8V4.4Z"/><path d="M10 5.2v11.4"/></svg>`,
    user: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="6.8" r="3"/><path d="M4.2 16.5c.8-2.9 3-4.5 5.8-4.5s5 1.6 5.8 4.5"/></svg>`,
    users: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="7.6" cy="7.2" r="2.6"/><path d="M2.8 16c.6-2.6 2.4-4 4.8-4s4.2 1.4 4.8 4"/><path d="M12.6 4.8a2.6 2.6 0 0 1 0 5M14.6 12.2c1.4.5 2.3 1.8 2.6 3.8"/></svg>`,
    calendar: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4.2" width="14" height="12.6" rx="2"/><path d="M3 8.2h14M7 2.8v2.8M13 2.8v2.8"/></svg>`,
    edit: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M12.8 4.2l3 3L7.4 15.6l-3.6.6.6-3.6 8.4-8.4Z"/></svg>`,
    trash: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M3.6 5.6h12.8M8 5.6V3.8h4v1.8M5.2 5.6l.8 10.8a1.2 1.2 0 0 0 1.2 1.1h5.6a1.2 1.2 0 0 0 1.2-1.1l.8-10.8"/></svg>`,
    download: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10 3v9.4M6.2 8.8L10 12.6l3.8-3.8M3.6 14.4v1.4a1.2 1.2 0 0 0 1.2 1.2h10.4a1.2 1.2 0 0 0 1.2-1.2v-1.4"/></svg>`,
    upload: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10 12.6V3.2M6.2 7L10 3.2 13.8 7M3.6 14.4v1.4a1.2 1.2 0 0 0 1.2 1.2h10.4a1.2 1.2 0 0 0 1.2-1.2v-1.4"/></svg>`,
    play: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M6.4 4.2l9 5.8-9 5.8V4.2Z"/></svg>`,
    sparkle: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M10 2.8l1.6 4.6 4.6 1.6-4.6 1.6L10 15.2l-1.6-4.6L3.8 9l4.6-1.6L10 2.8Z"/><path d="M15.4 13.6l.6 1.6 1.6.6-1.6.6-.6 1.6-.6-1.6-1.6-.6 1.6-.6.6-1.6Z"/></svg>`,
    gauge: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M3.4 14.2a7 7 0 1 1 13.2 0"/><path d="M10 12.2l3.2-4"/><circle cx="10" cy="12.4" r="1" fill="currentColor"/></svg>`,
    chart: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M3.4 16.6h13.2M5.8 13.6V9.8M9.4 13.6V6.2M13 13.6v-5M16.4 4.2"/></svg>`,
    server: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect x="3.2" y="3.4" width="13.6" height="5.4" rx="1.4"/><rect x="3.2" y="11.2" width="13.6" height="5.4" rx="1.4"/><path d="M6.2 6.1h.1M6.2 13.9h.1"/></svg>`,
    weather: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M6.2 15.6h8.2a3 3 0 0 0 .3-6 4.4 4.4 0 0 0-8.5.9 2.6 2.6 0 0 0 0 5.1Z"/></svg>`,
    brush: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M15.8 3.4L9 10.2M9 10.2l-1.6-.2c-1.8 0-3 1.4-3 3.2 0 1-.4 2-1.2 2.6 3.8.8 6.6-.6 6.2-4l-.4-1.6Z"/></svg>`,
    scissors: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="5.6" cy="6" r="2.2"/><circle cx="5.6" cy="14" r="2.2"/><path d="M7.6 7.2l8.6 7M7.6 12.8l8.6-7"/></svg>`,
    target: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="6.8"/><circle cx="10" cy="10" r="3.4"/><circle cx="10" cy="10" r=".6" fill="currentColor"/></svg>`,
    vein: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M3.2 4.6C7 4.6 9.4 7.4 12.2 10H16.6"/><path d="M3.2 10H16.6"/><path d="M3.2 15.4C7 15.4 9.4 12.6 12.2 10"/><circle cx="16.8" cy="10" r="1.7" fill="currentColor"/><circle cx="3.2" cy="4.6" r="1.1" fill="currentColor"/><circle cx="3.2" cy="15.4" r="1.1" fill="currentColor"/></svg>`,
    tool: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M12.6 3.4a3.6 3.6 0 0 0-3.4 4.8L3.6 13.8a1.6 1.6 0 0 0 2.3 2.3l5.6-5.6a3.6 3.6 0 0 0 4.8-3.4l-2.2 2.2-2.2-.4-.4-2.2 2.2-2.2-1.1-1.1Z"/></svg>`,
    rocket: `<svg ${wh} viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M11.6 13.2l-4.8-4.8c1.6-3.6 4.4-5.6 9.4-5.6 0 5-2 7.8-4.6 10.4Z"/><path d="M6.8 8.4L4 8.2 2.8 10.8l3.4.6M11.6 13.2l.2 2.8-2.6 1.2-.6-3.4M4.4 15.6c.4-1.2 1.2-2 2.2-2.2"/></svg>`
  };
  wrap.innerHTML = paths[kind] || paths.review;
  return wrap;
}

function quadIconNode(quadKey, size = 15) {
  if (quadKey === "灵感池") return uiSvgNode("bulb", size);
  const colors = {
    "重要紧急": "#ef4444",
    "重要不紧急": "#f59e0b",
    "紧急不重要": "#3b82f6",
    "不重要不紧急": "#94a3b8"
  };
  const dot = document.createElement("span");
  dot.style.cssText = `display:inline-block;width:9px;height:9px;border-radius:50%;background:${colors[quadKey] || "#94a3b8"};flex-shrink:0;`;
  return dot;
}

/* ===================== Design System: single icon registry =====================
 * Rule: app chrome never renders pictograph emoji. Icons come ONLY from uiSvgNode()
 * (20x20, 1.65 stroke, currentColor). Legacy emoji values (e.g. icons stored in data
 * or chosen by AI for mini-apps) are mapped to the nearest SVG via EMOJI_ICON_MAP.
 * User / chat content is never passed through this mapping.
 * ============================================================================== */
/* @icon-map-begin */
const EMOJI_ICON_MAP = {
  "🤖": "models", "🧠": "models", "🗂": "grid", "📋": "promises", "☑": "promises", "✅": "check_circle",
  "📰": "briefing", "🗞": "briefing", "📅": "calendar", "🗓": "calendar", "📌": "pin", "📍": "pin",
  "💬": "chat", "💭": "chat", "🗨": "chat", "🐧": "chat", "👤": "user", "👥": "users", "🤝": "users",
  "⚡": "tasks", "🔥": "flame", "📚": "book", "📓": "book", "📖": "book", "🌐": "globe", "🔗": "link",
  "🧩": "app", "📦": "archive", "🗃": "archive", "📄": "doc", "📝": "doc", "📃": "doc", "📑": "doc",
  "📊": "slides", "📈": "chart", "📉": "chart", "🎨": "brush", "🖌": "brush", "🌤": "weather", "☀": "weather",
  "🖥": "server", "💻": "code", "⌨": "code", "🛠": "tool", "🔧": "tool", "🔨": "tool", "⚙": "settings",
  "🎛": "palette", "🔍": "search", "🔎": "search", "🔄": "sync", "🔃": "sync", "🔁": "sync",
  "⚠": "warn", "❗": "warn", "❌": "ban", "🚫": "ban", "⛔": "ban", "⭐": "star", "🌟": "star",
  "🛡": "shield", "🔐": "lock", "🔒": "lock", "🔑": "lock", "🚀": "rocket", "✨": "sparkle", "🎯": "target",
  "💡": "bulb", "⏰": "clock", "⏳": "clock", "🕘": "clock", "🕒": "clock", "⏱": "clock",
  "🖼": "image", "📷": "image", "🎬": "video", "📹": "video", "🎵": "audio", "🎙": "audio", "🎧": "audio",
  "📎": "attach", "📁": "folder", "📂": "folder", "💾": "download", "📥": "download", "📤": "upload",
  "✂": "scissors", "⚖": "gauge", "🔬": "search", "🧭": "target", "🎉": "check_circle", "🟢": "check_circle",
  "📡": "filter", "🧰": "tool", "🏷": "pin"
};
/* @icon-map-end */

const PICTOGRAPH_RE = /(?:[\u{1F000}-\u{1FAFF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}\u{2B00}-\u{2BFF}\u{231A}\u{231B}\u{23E9}-\u{23FA}\u{3030}\u{303D}](?:\u{FE0F}|\u{200D}[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}])*)[\u{FE0F}\u{200D}]?\s?/gu;
const PICTOGRAPH_KEEP = new Set(["✓", "✕", "✎", "✔", "✗"]);

function stripPictographs(str) {
  if (!str) return str;
  return String(str).replace(PICTOGRAPH_RE, (m) => (PICTOGRAPH_KEEP.has(m.trim()) ? m : "")).replace(/^\s+/, "");
}

function iconKeyFor(v) {
  if (!v) return "";
  const s = String(v).trim();
  if (s.startsWith("svg:")) return s.slice(4);
  const base = s.replace(/[\u{FE0F}\u{200D}]/gu, "");
  if (EMOJI_ICON_MAP[base]) return EMOJI_ICON_MAP[base];
  const first = Array.from(base)[0] || "";
  return EMOJI_ICON_MAP[first] || "";
}

/** Render any icon value (svg:key / key / legacy emoji) as a unified SVG node, or a fallback key. */
function iconNode(v, size = 16, fallback = "") {
  const key = iconKeyFor(v) || fallback;
  if (!key) return null;
  const n = uiSvgNode(key, size);
  n.classList.add("ui-ico");
  return n;
}

/** Icon for artifacts / mini-apps by kind, independent of the emoji the AI picked. */
function artifactIconNode(kind, size = 15) {
  const k = String(kind || "").toLowerCase();
  const key = k === "miniapp" || k === "app" || k === "html" ? "app"
    : (k === "slides" || k === "ppt" ? "slides"
    : (k === "code" ? "code"
    : (k === "image" ? "image" : "doc")));
  return iconNode("svg:" + key, size);
}

function fileKindIconKey(kindOrExt) {
  const k = String(kindOrExt || "").toLowerCase();
  if (/^(img|image|png|jpe?g|gif|webp|heic)$/.test(k)) return "image";
  if (/^(video|mp4|mov|avi|mkv)$/.test(k)) return "video";
  if (/^(audio|mp3|wav|m4a|aac|silk|amr)$/.test(k)) return "audio";
  if (/^(dmg|exe|pkg|zip|rar|7z)$/.test(k)) return "archive";
  if (/^(doc|docx|pdf|txt|md)$/.test(k)) return "doc";
  return "file";
}

