// TURZX Studio: editor de telas
const $ = (s) => document.querySelector(s);
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k != null) e.append(k.nodeType ? k : document.createTextNode(k));
  return e;
};

let cfg, catalog = {}, fonts = [], media = [], values = {}, editorValues = {};
let themeCatalog = [], copyThemeId = null;
let aiProposal = null;
let inspectorSelection = "";
let lastLayersSignature = "", lastSourcesSignature = "";
let sel = 0;            // tela selecionada no editor
let selW = null;        // índice do widget selecionado
let scale = 1;
let liveIndex = 0;
let videoErrors = {};
let lastDeviceInfo = null, wallpaperActive = "", wallpaperError = "";

const SIZES = { landscape: [800, 480], landscape_flipped: [800, 480], portrait: [480, 800], portrait_flipped: [480, 800] };
const orientationMode = (value) => String(value || "").startsWith("portrait") ? "portrait" : "landscape";
const PRESET_THEME_BY_SKIN = {
  "苹果": "apple", "简约": "minimal", "极客": "geek",
  "赛博霓虹": "neon", "森系自然": "forest", "暖阳日落": "sunset",
  "高达机甲": "gundam", "EVE深空": "eve", "摇滚粉蓝": "bocchi", "EVA机库": "eva", "黑客终端": "hacker",
  "水墨山河": "ink", "TRON光轮": "tron", "红黑漫画": "persona", "琥珀实验室": "lab", "Nothing点阵": "nothing", "经典麦金塔": "mac", "战术小队": "tactical"
};
const PRESET_THEME_IDS = new Set(Object.values(PRESET_THEME_BY_SKIN));
const activePresetTheme = () => cfg?.settings?.active_theme_id || PRESET_THEME_BY_SKIN[cfg?.settings?.skin] || null;
function isPresetThemeOwner(owner) { return PRESET_THEME_IDS.has(owner) || String(owner || "").startsWith("custom_"); }
function visibleScreen(s) {
  const owner = s.theme_id, active = activePresetTheme();
  return !owner || !isPresetThemeOwner(owner) || !active || owner === active;
}
function isMusicScreen(s) {
  return s.theme_role === "music" || !!s.auto_on_music ||
    /(^|_)(music|audio)(_|$)/.test(s.preset_id || "") ||
    (s.widgets || []).some((w) => w.type === "lyric" || w.type === "album");
}
const SKIN_KEYS = { bg1: "背景 1", bg2: "背景 2", accent: "强调色", accent2: "强调色 2", text: "主文字",
  muted: "次要文字", panel: "面板颜色", warn: "警告色" };
const HISTORY_KEYS = ["cpu_percent", "ram_percent", "gpu_percent", "gpu_temp", "cpu_temp", "fps", "net_down", "net_up",
  "ping_ms", "disk_read_kbps", "disk_write_kbps"];

// 变量没有实时值时显示的中文含义，避免编辑器预览出现空白或英文键名。
const VARIABLE_LABELS = {
  time_s: "时间（含秒）", time: "时间", date: "日期", weekday: "星期", day: "日", month: "月份",
  uptime: "运行时长", hostname: "电脑名称",
  cpu_percent: "处理器占用", cpu_temp: "处理器温度", cpu_power: "处理器功耗", cpu_freq: "处理器频率",
  cpu_cores: "处理器核心线程", cpu_vendor: "处理器厂商", cpu_name: "处理器型号", cpu_name_full: "处理器完整型号",
  gpu_percent: "显卡占用", gpu_temp: "显卡温度", gpu_power: "显卡功耗", gpu_clock: "显卡频率", gpu_fan: "显卡风扇",
  gpu_vendor: "显卡厂商", gpu_name: "显卡型号", gpu_name_full: "显卡完整型号", gpu_mem_used: "已用显存",
  gpu_mem_total: "显存总量", gpu_mem_percent: "显存占用",
  ram_percent: "内存占用", ram_used: "已用内存", ram_total: "内存总量",
  fps: "游戏帧率", frametime: "帧时间", fps_app: "当前游戏",
  disk_read_kbps: "磁盘读取速度", disk_write_kbps: "磁盘写入速度",
  net_down: "下载速度", net_up: "上传速度", ping_ms: "网络延迟", ping_jitter_ms: "网络抖动", ping_loss: "丢包率",
  media_title: "歌曲名", media_artist: "歌手", media_album: "专辑名", media_status: "播放状态", media_app: "播放器",
  media_progress: "播放进度", media_position: "已播放时间",
  media_lyric: "当前歌词", media_lyric_next: "下一句歌词", media_lyric_prev: "上一句歌词",
  media_lyric_translation: "歌词翻译", media_lyric_source: "歌词来源",
  disk_percent: "系统盘占用率",
  disk_c_percent: "系统盘占用率", disk_c_used: "系统盘已用量", disk_c_total: "系统盘总容量",
  disk_c_free: "系统盘可用空间", disk_c_label: "系统盘卷标",
  weather_city: "天气城市", weather_temp: "天气温度", weather_desc: "天气状况", weather_feels: "体感温度",
  weather_hum: "湿度", weather_wind: "风速", weather_max: "今日最高温", weather_min: "今日最低温", weather_rain: "降水概率",
  weather_sunrise: "日出时间", weather_sunset: "日落时间", weather_wind_dir: "风向", weather_uv: "紫外线指数",
  media_duration: "歌曲总时长"
};
// 网页编辑器统一使用的完整示例数据：舞台、变量表、实时内容与字体预览都用它，保证所有控件可见且格式一致。
// 仅用于网页参考；实体副屏和“副屏实时画面”始终使用真实数据。
const EXAMPLE_VALUES = {
  cpu_percent: "41", cpu_freq: "5200", cpu_temp: "68", cpu_power: "72", cpu_cores: "8C / 16T",
  cpu_vendor: "AMD", cpu_name: "Ryzen 7 9700X", cpu_name_full: "AMD Ryzen 7 9700X 8-Core Processor",
  gpu_percent: "38", gpu_temp: "61", gpu_power: "118", gpu_mem_used: "3.8", gpu_mem_total: "12", gpu_mem_percent: "32", gpu_fan: "37", gpu_clock: "2450",
  gpu_vendor: "NVIDIA", gpu_name: "RTX 5070", gpu_name_full: "NVIDIA GeForce RTX 5070",
  ram_percent: "54", ram_used: "8.6", ram_total: "16", fps: "144", frametime: "6.9", fps_app: "Counter-Strike 2",
  disk_percent: "46", disk_c_percent: "46", disk_c_used: "188", disk_c_total: "407", disk_c_free: "219", disk_c_label: "系统盘",
  disk_read_kbps: "0.24", disk_write_kbps: "1.86", net_down: "1.25", net_up: "0.18", ping_ms: "12", ping_jitter_ms: "0.8", ping_loss: "0.4",
  media_title: "海阔天空", media_artist: "Beyond", media_album: "乐与怒", media_status: "播放中", media_app: "网易云音乐", media_progress: "34.3", media_position: "1:47", media_duration: "5:12",
  media_lyric: "让晚风把今天轻轻翻页", media_lyric_next: "把未做完的梦留给明天", media_lyric_prev: "", media_lyric_translation: "The evening breeze gently turns today's page", media_lyric_source: "编辑器示例",
  weather_city: "成都", weather_icon: "sun", weather_temp: "24", weather_feels: "25", weather_desc: "晴朗", weather_hum: "58", weather_wind: "12", weather_max: "28", weather_min: "18", weather_rain: "10", weather_uv: "5", weather_wind_dir: "126", weather_sunrise: "06:12", weather_sunset: "18:45",
  hostname: "NIKU", uptime: "1天3小时26分钟"
};

function variableChineseName(key) {
  // 静态中文名优先；D/E 盘等动态变量生成中文名，未来新增变量使用后端中文目录。
  let fallback = VARIABLE_LABELS[key];
  if (!fallback) {
    const disk = /^disk_([a-z])_(percent|used|total|free|label)$/.exec(key);
    if (disk) {
      const what = { percent: "占用率", used: "已用量", total: "总容量", free: "可用空间", label: "卷标" }[disk[2]];
      fallback = disk[1].toUpperCase() + "盘" + what;
    }
  }
  if (!fallback) fallback = catalog[key] || key;
  return fallback;
}

// 网页编辑器专用求值：凡是定义了示例的变量，无论真实读数是 0、其他数值还是正在播放，都统一显示示例。
// 未定义示例的系统变量（时间、日期等）才使用实时值或中文含义；实体副屏不使用这里的任何结果。
function editorExampleValue(key, fmt) {
  if (!Object.prototype.hasOwnProperty.call(EXAMPLE_VALUES, key)) return null;
  const raw = editorValues[key] ?? EXAMPLE_VALUES[key], fixed = /^\.(\d+)f$/.exec(fmt);
  if (fixed && raw !== "" && Number.isFinite(Number(raw))) return Number(raw).toFixed(Number(fixed[1]));
  return String(raw);
}

function liveVariableValue(expr) {
  const split = expr.indexOf(":");
  const key = split >= 0 ? expr.slice(0, split) : expr;
  const fmt = split >= 0 ? expr.slice(split + 1) : "";
  let value = values[key];
  const example = editorExampleValue(key, fmt);
  if (example !== null) return example;
  const fallback = variableChineseName(key);
  if (value === undefined || value === null || (typeof value === "string" && ["", "—"].includes(value.trim()))) return fallback;
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return fallback;
    const fixed = /^\.(\d+)f$/.exec(fmt);
    if (fixed) value = value.toFixed(Number(fixed[1]));
    return String(value);
  }
  return String(value);
}
function renderLiveTemplate(template) {
  return String(template ?? "").replace(/\{([^{}]+)\}/g, (_, expr) => liveVariableValue(expr.trim()));
}
function currentFontPreviewText() {
  const w = widget();
  // 字体列表：文本控件显示实时变量结果，其他控件只显示其中文类型名称。
  if (w && w.type !== "text") return TYPE_LABEL[w.type] || w.type;
  let raw = "";
  if (w) {
    if (typeof w.text === "string" && w.text.trim()) raw = w.text;
  }
  if (!raw) return "实时显示 温度 123";
  const rendered = renderLiveTemplate(raw).replace(/\s+/g, " ").trim();
  return Array.from(rendered || "（空）").slice(0, 36).join("");
}
function updateFontPreviews() {
  const sample = currentFontPreviewText();
  document.querySelectorAll("img[data-font-preview]").forEach((img) => {
    if (img.dataset.fontSample === sample) return;
    img.dataset.fontSample = sample;
    img.src = "/api/font_preview.png?name=" + encodeURIComponent(img.dataset.fontPreview || "") + "&text=" + encodeURIComponent(sample);
    img.alt = sample;
  });
}
function updateLiveReadouts() {
  document.querySelectorAll("[data-live-var]").forEach((button) => {
    button.textContent = button.dataset.liveLabel || "";
  });
  document.querySelectorAll("[data-live-template]").forEach((preview) => {
    const raw = preview.dataset.liveTemplate === "input"
      ? (document.querySelector("#props textarea")?.value ?? "")
      : preview.dataset.liveTemplate || "";
    const rendered = renderLiveTemplate(raw).trim();
    preview.textContent = "实时内容：" + (rendered || "（空）");
  });
  updateFontPreviews();
}

// ------------------------------------------------------------ tipos de widget

const TYPES = {
  text:   { label: "文本", make: () => ({ text: "CPU {cpu_percent:.0f}%", w: 220, h: 40, size: 26, color: "$text", font: "msyh.ttc", align: "left" }) },
  clock:  { label: "时钟", type: "text", make: () => ({ text: "{time_s}", w: 300, h: 80, size: 64, color: "$text", font: "msyhbd.ttc", align: "center" }) },
  bar:    { label: "进度条", make: () => ({ value: "cpu_percent", w: 240, h: 14, color: "$accent", bg: "#ffffff22", min: 0, max: 100 }) },
  gauge:  { label: "仪表盘", make: () => ({ value: "cpu_percent", w: 160, h: 160, color: "$accent", bg: "#ffffff1a", label: "CPU", min: 0, max: 100 }) },
  graph:  { label: "走势图", make: () => ({ value: "cpu_percent", w: 260, h: 80, color: "$accent", min: 0, max: 100 }) },
  panel:  { label: "面板", make: () => ({ w: 260, h: 160, fill: "$panel", radius: 18 }) },
  media:  { label: "图片/GIF/视频", make: () => ({ file: media[0] || "", w: 240, h: 240, fit: "cover", fps: 10 }) },
  weather_icon: { label: "天气图标", make: () => ({ w: 140, h: 140, color: "$text", color2: "$accent" }) },
  brand: { label: "CPU/GPU 标识", make: () => ({ device: "cpu", w: 340, h: 32, size: 18, color: "$text" }) },
  drives: { label: "硬盘 / SSD", make: () => ({ w: 480, h: 120, max: 4, bar: "$accent", color: "$text", muted: "$muted" }) },
  deco: { label: "装饰图案", make: () => ({ style: "rays", w: 300, h: 200, color: "#ffffff22", color2: "#ffffff0a" }) },
  vector: { label: "矢量插画", make: () => ({ type: "vector", style: "orbit", w: 250, h: 190, color: "$accent", color2: "$accent2", count: 3, radius: 1, speed: 1, opacity: 1 }) },
  forecast: { label: "天气预报", make: () => ({ w: 600, h: 150, days: 5, size: 18, color: "$text", muted: "$muted", icon_color: "$text", icon_color2: "$accent" }) },
  music: { label: "音乐律动", make: () => ({ style: "bars", w: 440, h: 38, bars: 32, gap: 2, color: "$accent", color2: "$accent2", color_react: true, bg: "#00000000", mirror: true, peaks: true }) },
  lyric: { label: "歌词", make: () => ({ w: 528, h: 250, size: 64, font: "msyhbd.ttc", color: "$text", muted: "$muted", show_translation: true }) },
  album: { label: "专辑封面", make: () => ({ w: 220, h: 220, radius: 28, accent: "$accent", accent2: "$accent2" }) },
};

const F = {
  text: (k, label) => ({ k, label, kind: "text" }),
  area: (k, label) => ({ k, label, kind: "area" }),
  num: (k, label, step = 1) => ({ k, label, kind: "num", step }),
  color: (k, label) => ({ k, label, kind: "color" }),
  bool: (k, label) => ({ k, label, kind: "bool" }),
  sel: (k, label, opts) => ({ k, label, kind: "select", opts }),
};
const ALIGN = [["left", "左对齐"], ["center", "居中"], ["right", "右对齐"]];
const VALIGN = [["middle", "垂直居中"], ["top", "顶部"], ["bottom", "底部"]];
const FIT = [["cover", "填充并裁切"], ["contain", "完整显示"], ["stretch", "拉伸"]];
const MUSIC_STYLES = [["bars", "经典柱状"], ["blocks", "LED 方块"], ["dots", "点阵音浪"], ["wave", "流光波形"],
  ["area", "极光山峦"]];
const numericKeys = () => Object.keys(catalog).filter((k) => k !== "day" && (typeof values[k] === "number" || ["cpu_temp", "cpu_power", "fps", "frametime"].includes(k))).map((k) => [k, `${k} — ${catalog[k]}`]);
const fontOpts = () => fonts.map((f) => [f, f]);
const mediaOpts = () => [["", "（无）"], ...media.map((m) => [m, m])];

const FIELDS = {
  vector: () => [F.sel("style", "矢量图形", [["orbit", "轨道仪与星舰光点（动态）"], ["chip", "处理器芯片与脉冲（动态）"], ["gpu_card", "双风扇显卡（动态）"],
      ["light_disc", "TRON 同心旋转光盘（动态）"], ["gears", "啮合旋转齿轮组（动态）"], ["ink_bamboo", "水墨竹枝与摆动竹叶（动态）"],
      ["star_burst", "漫画星爆与四角星（动态）"], ["dot_glyph", "点阵脉冲环（动态）"], ["pixel_computer", "像素电脑与闪烁光标（动态）"], ["radar", "矢量雷达扫掠（动态）"]]),
    F.color("color", "主色 1"), F.color("color2", "强调色 2"), F.num("opacity", "不透明度（0–1）", 0.05), F.num("speed", "动画速度倍率", 0.05), F.num("radius", "大小倍率", 0.1), F.num("count", "数量／环数／齿数样式")],
  text: () => [F.area("text", "文本（可使用 {变量}）"), F.sel("font", "字体", fontOpts()), F.num("size", "大小"),
    F.color("color", "颜色"), F.sel("align", "水平对齐", ALIGN), F.sel("valign", "垂直方向", VALIGN),
    F.bool("shadow", "阴影"), F.color("shadow_color", "阴影颜色")],
  panel: () => [F.color("fill", "填充颜色"), F.color("outline", "边框颜色"), F.num("outline_width", "边框粗细"),
    F.num("radius", "圆角")],
  bar: () => [F.sel("value", "数值", numericKeys()), F.num("min", "最小值"), F.num("max", "最大值"), F.color("color", "颜色"),
    F.color("bg", "背景"), F.num("radius", "圆角"), F.bool("vertical", "垂直方向"),
    F.text("label", "顶部标签（可选）"),
    F.num("warn_at", "达到此百分比时警告（%）"), F.color("warn_color", "警告颜色")],
  gauge: () => [F.sel("value", "数值", numericKeys()), F.num("min", "最小值"), F.num("max", "最大值"), F.color("color", "颜色"),
    F.color("bg", "弧线底色"), F.num("thickness", "粗细"), F.text("label", "标签"), F.text("unit", "单位"),
    F.text("text", "中心文本（可选）"), F.bool("show_value", "显示数值"), F.sel("font", "字体", fontOpts()),
    F.num("size", "文字大小"), F.color("text_color", "文字颜色"), F.color("label_color", "标签文字颜色"),
    F.num("warn_at", "达到此百分比时警告（%）"), F.color("warn_color", "警告颜色")],
  graph: () => [F.sel("value", "数值（2 分钟历史）", HISTORY_KEYS.map((k) => [k, `${k} — ${catalog[k] || ""}`])),
    F.num("min", "最小值"), F.text("max", "最大值（数字或 auto）"), F.color("color", "颜色"), F.color("bg", "背景"),
    F.num("thickness", "曲线粗细"), F.bool("fill", "填充区域"), F.num("radius", "圆角"),
    F.text("label", "顶部标签（留空自动显示中文名）")],
  media: () => [F.sel("file", "文件", mediaOpts()), F.sel("fit", "适配方式", FIT), F.num("fps", "GIF / 视频帧率上限"),
    F.num("speed", "GIF 播放速度", 0.1), F.num("radius", "圆角"), F.num("opacity", "不透明度（0–1）", 0.05)],
  weather_icon: () => [F.color("color", "云朵颜色"), F.color("color2", "太阳/雨滴颜色")],
  brand: () => [F.sel("device", "部件", [["cpu", "CPU"], ["gpu", "GPU"]]),
    F.sel("style", "标志样式", [["badge", "彩色徽标"], ["text", "仅显示品牌名"]]),
    F.bool("show_name", "在旁边显示型号"), F.bool("full_name", "显示完整型号"),
    F.sel("font", "字体", fontOpts()), F.num("size", "大小"), F.color("color", "型号文字颜色")],
  drives: () => [F.text("letters", "仅显示这些盘符（例如 C,D；留空 = 全部）"), F.num("max", "最多显示磁盘数"),
    F.bool("show_label", "显示卷标"), F.sel("font", "字体", fontOpts()), F.num("size", "大小"),
    F.color("color", "文字颜色"), F.color("muted", "可用空间文字颜色"), F.color("bar", "进度条颜色"),
    F.color("bg", "进度条底色"), F.num("warn_at", "达到此百分比时警告（%）"), F.color("warn_color", "警告颜色")],
  deco: () => [F.sel("style", "图案", [["rays", "能量射线"], ["glow", "柔光辉光"], ["aurora", "苹果极光"], ["orb", "星球队体"],
      ["stars", "星星"], ["spiral", "漩涡"], ["leaf", "叶片徽记"], ["grid", "HUD 网格"],
      ["scanlines", "扫描线"], ["dot_matrix", "点阵背景"], ["hex", "蜂巢纹"], ["crosshair", "准星"], ["stripes", "赛道条纹"],
      ["speedlines", "速度线"], ["checker", "棋盘格"], ["skyline", "城市天际线"], ["camo", "迷彩"],
      ["chevrons", "箭羽纹"], ["motes", "漂浮光尘（动态）"], ["fireflies", "萤火虫（动态）"],
      ["embers", "上升余烬（动态）"], ["glint", "流动微光（动态）"],
      ["neon_rails", "霓虹追光边框（动态）"], ["scanbeam", "终端扫描光束（动态）"],
      ["starfield", "深空呼吸星场（动态）"], ["orbit", "矢量轨道仪（动态）"],
      ["sparkles", "闪耀四角星（动态）"], ["chip", "矢量处理器图标（动态）"],
      ["gpu_card", "矢量双风扇显卡（动态）"], ["matrix_rain", "矩阵代码雨（动态）"],
      ["ink_bamboo", "水墨竹叶（动态）"], ["light_disc", "TRON旋转光盘（动态）"], ["star_burst", "漫画星爆（动态）"],
      ["gears", "矢量齿轮组（动态）"], ["dot_glyph", "点阵脉冲环（动态）"], ["pixel_computer", "像素电脑（动态）"], ["radar", "矢量雷达（动态）"]]),
    F.color("color", "颜色 1"), F.color("color2", "颜色 2"), F.num("count", "数量"), F.num("step", "间距"),
    F.num("thickness", "粗细"), F.num("radius", "光点 / 星芒大小", 0.1), F.num("speed", "动画速度倍率", 0.05),
    F.num("tail", "拖尾长度（像素）"), F.num("period", "扫描周期（秒）", 0.5),
    F.num("seed", "随机变化（数字）"), F.num("cx", "中心 X（0–1）", 0.05),
    F.num("cy", "中心 Y（0–1）", 0.05)],
  forecast: () => [F.num("days", "天数（1–5）"), F.sel("font", "字体", fontOpts()), F.num("size", "大小"),
    F.color("color", "日期文字颜色"), F.color("muted", "温度文字颜色"), F.color("icon_color", "云朵颜色"),
    F.color("icon_color2", "太阳/雨滴颜色")],
  music: () => [F.sel("style", "律动样式", MUSIC_STYLES), F.num("bars", "频段数量（柱数 / 采样数）"),
    F.num("gap", "间距（经典柱 / 方块 / 点阵）"), F.color("color", "起始颜色"),
    F.color("color2", "结束颜色"), F.bool("color_react", "颜色随声音变化（音量与低中高音）"),
    F.color("bg", "背景颜色"), F.bool("mirror", "左右镜像（部分样式适用）"),
    F.bool("peaks", "显示峰值标记")],
  lyric: () => [F.sel("font", "歌词字体", fontOpts()), F.num("size", "当前句字号"), F.color("color", "当前句颜色"),
    F.color("muted", "翻译文字颜色"), F.bool("show_translation", "显示歌词翻译")],
  album: () => [F.num("radius", "圆角"), F.color("accent", "主题光晕色"), F.color("accent2", "后备封面渐变色")],
};
const TYPE_LABEL = { brand: "CPU/GPU", drives: "硬盘", vector: "矢量插画", deco: "装饰图案", text: "文本", bar: "进度条", gauge: "仪表盘", graph: "走势图", panel: "面板", media: "媒体",
  weather_icon: "天气图标", forecast: "天气预报", music: "音乐律动", lyric: "歌词", album: "专辑封面" };

// ------------------------------------------------------------ API

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", body: typeof body === "string" || body instanceof Blob ? body : JSON.stringify(body) });
  return r.json();
}

let saveTimer = null;
const undoStack = [], redoStack = [];
let lastSaved = null;

function syncHistoryButtons() {
  if ($("#undoBtn")) $("#undoBtn").disabled = !undoStack.length;
  if ($("#redoBtn")) $("#redoBtn").disabled = !redoStack.length;
}

function undoEdit() {
  if (!undoStack.length) return;
  redoStack.push(JSON.stringify(cfg)); restore(undoStack.pop());
}

function redoEdit() {
  if (!redoStack.length) return;
  undoStack.push(JSON.stringify(cfg)); restore(redoStack.pop());
}

$("#undoBtn").addEventListener("click", undoEdit);
$("#redoBtn").addEventListener("click", redoEdit);

function restore(json) {
  clearTimeout(saveTimer); saveTimer = null;
  cfg = JSON.parse(json); lastSaved = json;
  sel = Math.min(sel, cfg.screens.length - 1);
  if (selW != null && selW >= (screen()?.widgets.length || 0)) selW = null;
  api("/api/config", cfg).then(refreshPreview);
  syncSettingsControls(); renderSkins(); renderScreens(); renderAll(); initLayouts();
  syncHistoryButtons();
}

// 主题切换、自定义主题保存等服务器操作前，先落盘尚未到防抖时间的编辑，避免丢失刚改的颜色/文字。
async function flushPendingSave() {
  if (!saveTimer) return true;
  clearTimeout(saveTimer); saveTimer = null;
  try {
    const r = await api("/api/config", cfg);
    $("#saveState").textContent = r.ok ? "已保存 ✓" : "保存失败";
    return !!r.ok;
  } catch { $("#saveState").textContent = "保存失败"; return false; }
}

function save(refreshProps = false) {
  const json = JSON.stringify(cfg);
  if (lastSaved && json !== lastSaved) {
    undoStack.push(lastSaved); if (undoStack.length > 100) undoStack.shift();
    redoStack.length = 0;
  }
  lastSaved = json;
  syncHistoryButtons();
  $("#saveState").textContent = "正在保存…";
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    saveTimer = null;
    const r = await api("/api/config", cfg);
    $("#saveState").textContent = r.ok ? "已保存 ✓" : "保存失败";
    refreshPreview();
  }, 350);
  renderOverlay();
  renderLayers();
  if (refreshProps) renderProps();
}

// ------------------------------------------------------------ helpers

const screen = () => cfg.screens[sel];
const widget = () => (selW != null ? screen()?.widgets[selW] : null);
const logicalSize = () => SIZES[cfg.settings.orientation] || SIZES.landscape;
const skinOf = (s) => cfg.skins[(s && s.skin) || cfg.settings.skin] || Object.values(cfg.skins)[0];

function resolveHex(v, s) {
  if (typeof v === "string" && v.startsWith("$")) v = skinOf(s)[v.slice(1)] || "#ffffff";
  return /^#[0-9a-f]{6}/i.test(v || "") ? v.slice(0, 7) : "#ffffff";
}

function colorInput(value, onChange, s) {
  const txt = el("input", { value: value || "", list: "skinVars", placeholder: "#rrggbb、#rrggbbaa 或 $accent" });
  const pick = el("input", { type: "color", value: resolveHex(value, s) });
  txt.addEventListener("change", () => { pick.value = resolveHex(txt.value, s); onChange(txt.value); });
  pick.addEventListener("input", () => {
    const alpha = /^#[0-9a-f]{8}$/i.test(txt.value) ? txt.value.slice(7) : "";
    txt.value = pick.value + alpha; onChange(txt.value);
  });
  return el("div", { class: "colorRow" }, txt, pick);
}

function fieldEditor(obj, f, onChange, s) {
  const set = (v) => { if (v === "" || v === undefined) delete obj[f.k]; else obj[f.k] = v; onChange(); };
  let input;
  if (f.kind === "select" && f.k === "font") {
    const current = obj[f.k] || "";
    const sample = currentFontPreviewText();
    const picker = el("div", { class: "font-picker" });
    for (const name of ["", ...fonts]) {
      const btn = el("button", {
        type: "button", "aria-label": "中文字体实时预览",
        onclick: () => {
          if (name) obj[f.k] = name; else delete obj[f.k];
          picker.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b === btn));
          onChange();
        }
      }, el("img", {
        src: "/api/font_preview.png?name=" + encodeURIComponent(name) + "&text=" + encodeURIComponent(sample),
        alt: sample, draggable: "false", "data-font-preview": name, "data-font-sample": sample
      }));
      if (name === current) btn.classList.add("active");
      picker.append(btn);
    }
    return el("div", { class: "field" }, el("span", {}, f.label), picker);
  }
  if (f.kind === "bool") {
    const defTrue = f.k === "show_value" || f.k === "fill" || f.k === "color_react";
    input = el("input", { type: "checkbox" });
    input.checked = obj[f.k] ?? defTrue;
    input.addEventListener("change", () => { obj[f.k] = input.checked; onChange(); });
    return el("label", { class: "field check" }, input, f.label);
  }
  if (f.kind === "color") input = colorInput(obj[f.k], (v) => set(v), s);
  else if (f.kind === "select") {
    input = el("select", {}, ...f.opts.map(([v, l]) => el("option", { value: v }, l)));
    if (obj[f.k] !== undefined && !f.opts.some(([v]) => v === obj[f.k])) input.prepend(el("option", { value: obj[f.k] }, obj[f.k]));
    if (obj[f.k] === undefined && !f.opts.some(([v]) => v === "")) input.prepend(el("option", { value: "" }, "（默认）"));
    input.value = obj[f.k] ?? "";
    input.addEventListener("change", () => set(input.value));
  } else if (f.kind === "area") {
    input = el("textarea", {}, obj[f.k] ?? "");
    input.addEventListener("input", () => set(input.value));
    const quickVariables = [
      // 时间与日期
      ["time_s", "时间（含秒）"], ["time", "时间"], ["date", "日期"], ["weekday", "星期"],
      ["day", "日", "日"], ["month", "月份"], ["uptime", "运行时长"], ["hostname", "电脑名称"],
      // 处理器
      ["cpu_percent:.0f", "处理器占用", "%"], ["cpu_temp:.0f", "处理器温度", "℃"], ["cpu_power:.0f", "处理器功耗", " W"],
      ["cpu_freq:.0f", "处理器频率", " MHz"], ["cpu_cores", "处理器核心线程"], ["cpu_vendor", "处理器厂商"],
      ["cpu_name", "处理器型号"], ["cpu_name_full", "处理器完整型号"],
      // 显卡
      ["gpu_percent:.0f", "显卡占用", "%"], ["gpu_temp:.0f", "显卡温度", "℃"], ["gpu_power:.0f", "显卡功耗", " W"],
      ["gpu_clock:.0f", "显卡频率", " MHz"], ["gpu_fan:.0f", "显卡风扇", "%"], ["gpu_vendor", "显卡厂商"],
      ["gpu_name", "显卡型号"], ["gpu_name_full", "显卡完整型号"],
      ["gpu_mem_used", "已用显存", " GB"], ["gpu_mem_total", "显存总量", " GB"], ["gpu_mem_percent:.0f", "显存占用", "%"],
      // 内存与游戏
      ["ram_percent:.0f", "内存占用", "%"], ["ram_used", "已用内存", " GB"], ["ram_total", "内存总量", " GB"],
      ["fps", "游戏帧率", " FPS"], ["frametime", "帧时间", " ms"], ["fps_app", "当前游戏"],
      // 网络与系统盘
      ["net_down:.2f", "下载速度", " MB/s"], ["net_up:.2f", "上传速度", " MB/s"],
      ["ping_ms", "网络延迟", " ms"], ["ping_jitter_ms", "网络抖动", " ms"], ["ping_loss", "丢包率", "%"],
      ["disk_read_kbps:.2f", "磁盘读取速度", " MB/s"], ["disk_write_kbps:.2f", "磁盘写入速度", " MB/s"],
      ["disk_c_percent:.0f", "系统盘占用率", "%"], ["disk_c_used", "系统盘已用量", " GB"],
      ["disk_c_total", "系统盘总容量", " GB"], ["disk_c_free", "系统盘可用空间", " GB"], ["disk_c_label", "系统盘卷标"],
      // 天气
      ["weather_city", "天气城市"], ["weather_temp", "天气温度", "℃"], ["weather_desc", "天气状况"],
      ["weather_feels", "体感温度", "℃"], ["weather_hum", "湿度", "%"], ["weather_wind", "风速", " km/h"],
      ["weather_max", "今日最高温", "℃"], ["weather_min", "今日最低温", "℃"], ["weather_rain", "降水概率", "%"],
      ["weather_sunrise", "日出时间"], ["weather_sunset", "日落时间"], ["weather_wind_dir", "风向", "°"], ["weather_uv", "紫外线指数"],
      // 媒体播放与系统
      ["media_title", "歌曲名"], ["media_artist", "歌手"], ["media_album", "专辑名"], ["media_status", "播放状态"],
      ["media_app", "播放器"], ["media_progress:.0f", "播放进度", "%"], ["media_position", "已播放时间"], ["media_duration", "歌曲总时长"],
      ["media_lyric", "当前歌词"], ["media_lyric_next", "下一句歌词"], ["media_lyric_translation", "歌词翻译"]
    ];
    const chips = el("div", { class: "chips" }, ...quickVariables.map(([v, label, unit = ""]) =>
      el("button", {
        title: "点击插入" + label, "data-live-var": v, "data-live-label": label,
        onclick: () => { insertAtCursor(input, "{" + v + "}" + unit); set(input.value); }
      }, label)));
    const livePreview = el("div", { class: "live-content", "data-live-template": "input" },
      "实时内容：" + (renderLiveTemplate(input.value).trim() || "（空）"));
    input.addEventListener("input", updateLiveReadouts);
    return el("div", { class: "field" }, el("span", {}, f.label), input, chips, livePreview);
  } else {
    input = el("input", { type: f.kind === "num" ? "number" : "text", step: f.step, value: obj[f.k] ?? "" });
    input.addEventListener("input", () => {
      set(f.kind === "num" && input.value !== "" ? Number(input.value) : input.value);
      updateFontPreviews();
    });
  }
  return el("div", { class: "field" }, el("span", {}, f.label), input);
}

function insertAtCursor(ta, text) {
  const a = ta.selectionStart ?? ta.value.length, b = ta.selectionEnd ?? a;
  ta.value = ta.value.slice(0, a) + text + ta.value.slice(b);
  ta.focus(); ta.selectionStart = ta.selectionEnd = a + text.length;
}

// ------------------------------------------------------------ telas (lista à esquerda)

function renderScreens() {
  const ul = $("#screenList"); ul.innerHTML = "";
  cfg.screens.forEach((s, i) => {
    if (!visibleScreen(s)) return;
    const chk = el("input", { type: "checkbox", title: s.auto_on_music ? "允许在播放音乐时自动显示"
      : s.auto_on_game ? "允许在玩游戏时自动显示" : "包含在轮播中" });
    chk.checked = s.enabled !== false;
    chk.addEventListener("click", (e) => e.stopPropagation());
    chk.addEventListener("change", () => { s.enabled = chk.checked; save(); renderScreens(); });
    ul.append(el("li", { class: i === sel ? "active" : "", onclick: () => selectScreen(i) },
      chk, el("span", { class: "name" }, (s.kind === "device_video" ? "🎬 " : "") + (s.name || `屏幕 ${i + 1}`)),
      i === liveIndex ? el("span", { class: "live", title: "当前正在实体副屏显示" }, "● 实时") : null,
      el("span", { class: "tag" }, s.auto_on_music ? "音乐触发" : s.auto_on_game ? "游戏触发" : `${s.duration || 15}s`)));
  });
}

function selectScreen(i) {
  sel = Math.max(0, Math.min(i, cfg.screens.length - 1)); selW = null;
  renderScreens(); renderAll();
}

function renderLayers() {
  const ul = $("#layerList");
  const s = screen(); if (!s) return;
  const rows = [...s.widgets.keys()].reverse().map((i) => {
    const w = s.widgets[i];
    const fullDesc = w.type === "text"
      ? (renderLiveTemplate(w.text || "").replace(/\s+/g, " ").trim() || "（空）")
      : w.type === "media" ? w.file : w.value || "";
    return { i, w, fullDesc, desc: w.type === "text" ? fullDesc.slice(0, 46) : fullDesc };
  });
  const signature = `${sel}:${selW}:${JSON.stringify(rows.map(({ i, w, fullDesc, desc }) => [i, w.type, w.hidden, fullDesc.slice(0, 46), desc]))}`;
  if (signature === lastLayersSignature) return;
  lastLayersSignature = signature;
  ul.innerHTML = "";
  rows.forEach(({ i, w, fullDesc, desc }) => {
    ul.append(el("li", { class: i === selW ? "active" : "", onclick: () => { selW = i; renderOverlay(); renderLayers(); renderProps(); } },
      el("span", { class: "name" }, `${TYPE_LABEL[w.type] || w.type}  `, el("span", { class: "tag", title: w.type === "text" ? fullDesc : null }, desc)),
      w.hidden ? el("span", { class: "tag" }, "已隐藏") : null));
  });
}

// ------------------------------------------------------------ palco (prévia + caixas arrastáveis)

function fitStage() {
  const [w, h] = logicalSize();
  const wrap = $("#stageWrap").getBoundingClientRect();
  scale = Math.max(0.2, Math.min(1.25, (wrap.width - 20) / w, (wrap.height - 20) / h));
  const holder = $("#stageHolder");
  holder.style.width = `${w * scale}px`; holder.style.height = `${h * scale}px`;
  const st = $("#stage");
  st.style.width = `${w}px`; st.style.height = `${h}px`;
  st.style.transform = `scale(${scale})`;
}

function renderOverlay() {
  const ov = $("#overlay"); ov.innerHTML = "";
  const s = screen(); if (!s) return;
  s.widgets.forEach((w, i) => {
    if (w.hidden) return;
    const box = el("div", { class: "wbox" + (i === selW ? " sel" : "") },
      el("div", { class: "lbl" }, `${TYPE_LABEL[w.type]} · ${w.x},${w.y} · ${w.w}×${w.h}`), el("div", { class: "handle" }));
    Object.assign(box.style, { left: `${w.x}px`, top: `${w.y}px`, width: `${w.w}px`, height: `${w.h}px` });
    box.addEventListener("pointerdown", (e) => startDrag(e, i, e.target.classList.contains("handle")));
    ov.append(box);
  });
}

function startDrag(e, i, resize) {
  e.preventDefault(); e.stopPropagation();
  const w = screen().widgets[i];
  if (selW !== i) { selW = i; renderProps(); renderLayers(); }
  const sx = e.clientX, sy = e.clientY, o = { ...w };
  const [W, H] = logicalSize();
  const snap = (v) => ($("#showGrid").checked ? Math.round(v / 10) * 10 : Math.round(v));
  const move = (ev) => {
    const dx = (ev.clientX - sx) / scale, dy = (ev.clientY - sy) / scale;
    if (resize) { w.w = Math.max(8, snap(o.w + dx)); w.h = Math.max(8, snap(o.h + dy)); }
    else { w.x = Math.min(W - 8, Math.max(-w.w + 8, snap(o.x + dx))); w.y = Math.min(H - 8, Math.max(-w.h + 8, snap(o.y + dy))); }
    renderOverlay();
  };
  const up = () => {
    window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
    if (w.x !== o.x || w.y !== o.y || w.w !== o.w || w.h !== o.h) save(true); else renderOverlay();
  };
  window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  renderOverlay();
}

$("#overlay").addEventListener("pointerdown", (e) => {
  if (e.target.id === "overlay") { selW = null; renderOverlay(); renderLayers(); renderProps(); }
});

let previewBusy = false;
let editorPreviewAt = 0, editorPreviewKey = "";
function refreshPreview() {
  if (previewBusy || document.hidden) return;
  const live = $("#liveView").checked, key = live ? "live" : `editor:${sel}`, now = performance.now();
  // 编辑舞台需要单独绘制示例数据和动态背景：前台约 4 帧、失焦时 1 帧，把 CPU 留给实体副屏 30 帧；实时画面不受限。
  if (!live && key === editorPreviewKey && now - editorPreviewAt < (document.hasFocus() ? 250 : 1000)) return;
  editorPreviewAt = now; editorPreviewKey = key;
  previewBusy = true;
  const img = new Image();
  img.onload = img.onerror = () => { previewBusy = false; if (img.naturalWidth) $("#preview").src = img.src; };
  // 两种预览都使用轻量 JPEG，按屏幕刷新节奏更新。
  img.src = (live ? "/api/live.jpg" : `/api/preview/${sel}.jpg`) + `?t=${Date.now()}`;
}

// ------------------------------------------------------------ propriedades (direita)

function renderProps() {
  const p = $("#props"); p.innerHTML = "";
  const s = screen(); if (!s) return;
  const w = widget();
  const nextInspector = w ? "widget" : "screen";
  if (nextInspector !== inspectorSelection) {
    inspectorSelection = nextInspector;
    const quick = $("#quickPanel"); if (quick) quick.open = nextInspector === "screen";
  }
  if (!w) {
    $("#propTitle").textContent = "屏幕";
    $("#propKind").textContent = "屏幕设置";
    $("#selectionCrumb").textContent = `屏幕 / ${s.name || "未命名"}`;
    const bg = (s.background ||= { type: "gradient", color1: "$bg1", color2: "$bg2" });
    const skinOpts = [["", `（默认：${cfg.settings.skin}）`], ...Object.keys(cfg.skins).map((k) => [k, k])];
    const fields = [F.text("name", "名称"), F.num("duration", "轮播停留时长（秒）"),
      F.sel("kind", "类型", [["", "面板（可编辑控件）"], ["device_video", "副屏流畅视频（24 帧/秒）"]])];
    if (s.kind !== "device_video") fields.push(F.sel("skin", "此屏幕的皮肤", skinOpts));
    if (s.kind !== "device_video") fields.push(isMusicScreen(s)
      ? F.bool("auto_on_music", "仅播放音乐时自动显示（默认不加入普通轮播）")
      : F.bool("auto_on_game", "仅玩游戏时自动显示（默认不加入普通轮播）"));
    fields.forEach((f) => p.append(fieldEditor(s, f, () => { save(f.k === "kind"); renderScreens(); }, s)));
    if (s.kind === "device_video") {
      const vids = media.filter((m) => /\.(gif|webp|mp4|mkv|webm|mov|avi)$/i.test(m));
      p.append(fieldEditor(s, F.sel("file", "GIF 或视频", [["", "（请选择）"], ...vids.map((m) => [m, m])]), () => save(), s));
      p.append(el("p", { class: "muted" }, "副屏会把视频写入自身内存并独立播放，画面很流畅。" +
        "播放期间不会显示电脑监控信息（副屏无法在视频上叠加图像）。" +
        "副屏内存较小（约 10 MB），请在“媒体”页查看剩余空间。"));
      const err = videoErrors[sel];
      if (err) p.append(el("p", { class: "warn" }, `最近一次错误：${err}`));
      return;
    }
    p.append(el("h4", {}, "背景"));
    const bgFields = [F.sel("type", "类型", [["gradient", "渐变"], ["color", "纯色"], ["media", "图片/GIF/视频"]]),
      F.color("color1", "颜色 1")];
    if (bg.type !== "color" && bg.type !== "media") bgFields.push(F.color("color2", "颜色 2"),
      F.sel("direction", "渐变方向", [["vertical", "垂直方向"], ["horizontal", "水平"], ["diagonal", "对角"]]));
    if (bg.type === "media") bgFields.push(F.sel("file", "文件", mediaOpts()), F.sel("fit", "适配方式", FIT), F.num("fps", "GIF / 视频帧率上限"));
    bgFields.forEach((f) => p.append(fieldEditor(bg, f, () => save(f.k === "type"), s)));
    if (bg.type === "media") p.append(el("p", { class: "muted" }, "全屏视频背景速度较慢（约 1–2 帧/秒），建议使用静态图片或较小的 GIF。"));
    return;
  }
  if (w.type === "music" && !MUSIC_STYLES.some(([v]) => v === w.style)) w.style = "bars";
  $("#propTitle").textContent = TYPE_LABEL[w.type] || w.type;
  $("#propKind").textContent = "控件属性";
  $("#selectionCrumb").textContent = `屏幕 / ${s.name || "未命名"} / ${TYPE_LABEL[w.type] || w.type}`;
  const xy = el("div", { class: "xywh" });
  for (const k of ["x", "y", "w", "h"]) {
    const inp = el("input", { type: "number", value: w[k], title: k });
    inp.addEventListener("input", () => { w[k] = Number(inp.value) || 0; save(); });
    xy.append(inp);
  }
  p.append(el("div", { class: "field" }, el("span", {}, "位置与大小（x、y、宽、高）"), xy));
  (FIELDS[w.type] || (() => []))().forEach((f) => p.append(fieldEditor(w, f, () => save(), s)));
  if (w.type === "media" && /\.(gif|webp|mp4|mkv|webm|mov|avi)$/i.test(w.file || "")) {
    p.append(el("p", { class: "muted" }, `副屏预计帧率：约 ${estFps(w.w, w.h)} 帧/秒（此区域）` +
      "（副屏传输约 780 KB/s，区域越小越流畅）。"));
  }
  // 歌词固定参与三行排版，不提供“隐藏”开关；其它控件仍可临时隐藏。
  if (w.type !== "lyric") p.append(fieldEditor(w, F.bool("hidden", "隐藏"), () => save(), s));
  p.append(el("div", { class: "row" },
    el("button", { onclick: () => moveLayer(1) }, "移到上层"),
    el("button", { onclick: () => moveLayer(-1) }, "移到下层")));
  p.append(el("div", { class: "row" },
    el("button", { onclick: dupWidget }, "复制"),
    el("button", { class: "danger", onclick: delWidget }, "删除")));
}

const estFps = (w, h) => Math.max(0.1, Math.min(10, 780000 / (w * h * 3))).toFixed(1);

function moveLayer(d) {
  const ws = screen().widgets, j = selW + d;
  if (j < 0 || j >= ws.length) return;
  [ws[selW], ws[j]] = [ws[j], ws[selW]]; selW = j; save(true);
}
function dupWidget() {
  const w = widget(); if (!w) return;
  const c = structuredClone(w); c.x += 10; c.y += 10;
  screen().widgets.push(c); selW = screen().widgets.length - 1; save(true);
}
function delWidget() {
  if (selW == null) return;
  screen().widgets.splice(selW, 1); selW = null; save(true);
}

function addWidget(key) {
  const t = TYPES[key], [W, H] = logicalSize();
  const w = { type: t.type || key, ...t.make() };
  w.x = Math.round((W - w.w) / 2); w.y = Math.round((H - w.h) / 2);
  screen().widgets.push(w); selW = screen().widgets.length - 1; save(true);
}

// ------------------------------------------------------------ skins

function skinThemeOwner(name) {
  if (PRESET_THEME_BY_SKIN[name]) return PRESET_THEME_BY_SKIN[name];
  return Object.entries(cfg.custom_themes || {}).find(([, meta]) => meta.skin === name)?.[0] || "";
}

function renderSkins(forceSkin = "") {
  const name = forceSkin || cfg.settings.skin || Object.keys(cfg.skins)[0], skin = cfg.skins[name], box = $("#skinColors");
  const themeOwner = skinThemeOwner(name);
  if ($("#skinCurrentName")) $("#skinCurrentName").textContent = name;
  if ($("#skinCurrentMeta")) $("#skinCurrentMeta").textContent = themeOwner ? "主题专用皮肤 · 随主题自动启用" : "通用皮肤 · 可应用到任意主题";
  if ($("#skinSwatches")) {
    $("#skinSwatches").replaceChildren(...["bg1", "bg2", "accent", "accent2", "text"].map((key) => {
      const dot = el("i", { title: `${SKIN_KEYS[key]} ${skin[key] || ""}` }); dot.style.background = skin[key] || "#555"; return dot;
    }));
  }
  $("#renameSkin").disabled = !!themeOwner; $("#delSkin").disabled = !!themeOwner;
  $("#renameSkin").title = themeOwner ? "主题专用皮肤由主题管理" : "重命名当前通用皮肤";
  $("#delSkin").title = themeOwner ? "删除对应自定义主题或恢复主题默认" : "删除当前通用皮肤";
  box.innerHTML = "";
  for (const [k, label] of Object.entries(SKIN_KEYS)) {
    const row = colorInput(skin[k], (v) => { skin[k] = v; save(); }, null);
    box.append(el("div", { class: "field" }, el("span", {}, label), ...row.children));
  }
  for (const [k, label] of [["font_title", "标题字体"], ["font_num", "数字字体"]]) {
    const sel = el("select", {}, ...fonts.map((f) => el("option", { value: f }, f)));
    sel.value = skin[k] || "msyhbd.ttc";
    sel.addEventListener("change", () => { skin[k] = sel.value; save(); });
    box.append(el("div", { class: "field" }, el("span", {}, label), sel));
  }
  if ((skin.decor || []).length) {
    const chk = el("input", { type: "checkbox" }); chk.checked = !skin.decor_off;
    chk.addEventListener("change", () => { skin.decor_off = !chk.checked; save(); });
    box.append(el("label", { class: "check" }, chk, " 显示皮肤的装饰背景"));
  }
  $("#skinVars").innerHTML = "";
  Object.keys(SKIN_KEYS).forEach((k) => $("#skinVars").append(el("option", { value: `$${k}` })));
  updateCurrentThemeName();
}

function updateCurrentThemeName() {
  const label = $("#currentThemeName"); if (!label) return;
  const id = activePresetTheme();
  label.textContent = themeCatalog.find((t) => t.id === id)?.name || cfg.custom_themes?.[id]?.name || id || "自建屏幕";
  label.title = label.textContent;
}

async function applyOrdinarySkin(name) {
  if (!(await flushPendingSave())) { renderSkins(cfg.settings.skin); return false; }
  const before = JSON.stringify(cfg);
  const r = await fetch(`/api/skin/use?name=${encodeURIComponent(name)}`, { method: "POST" }).then((x) => x.json());
  if (r.error) { alert(r.error); renderSkins(cfg.settings.skin); return false; }
  undoStack.push(before); redoStack.length = 0; cfg = r.config; lastSaved = JSON.stringify(cfg);
  renderSkins(cfg.settings.skin); renderScreens(); renderAll();
  if ($("#tab-skins").classList.contains("active")) loadSkinGallery();
  return true;
}

// 皮肤画廊若选中了某套主题的专用皮肤，走与主题卡片相同的完整切换流程：
// 补齐并启用该主题的屏幕，而不是只改颜色让当前屏幕与轮播内容错位。
async function applyPresetTheme(id) {
  if (!(await flushPendingSave())) { alert("当前修改尚未保存，请稍后重试。"); return false; }
  const before = JSON.stringify(cfg);
  const r = await fetch(`/api/theme/apply?id=${encodeURIComponent(id)}`, { method: "POST" }).then((x) => x.json());
  if (r.error) { alert(r.error); return false; }
  undoStack.push(before); redoStack.length = 0;
  cfg = r.config; lastSaved = JSON.stringify(cfg);
  renderSkins(cfg.settings.skin); await initLayouts(); selectScreen(r.index);
  if ($("#tab-skins").classList.contains("active")) loadSkinGallery();
  return true;
}

$("#newSkin").addEventListener("click", () => {
  const n = prompt("新皮肤名称（将复制当前皮肤）："); if (!n || cfg.skins[n]) return;
  const source = cfg.settings.skin, active = cfg.settings.active_theme_id;
  cfg.skins[n] = structuredClone(cfg.skins[source]);
  cfg.settings.skin = n;
  cfg.screens.forEach((s) => { if (s.enabled && s.theme_id === active && s.skin === source) s.skin = n; });
  renderSkins(n); renderScreens(); renderAll(); save();
  if ($("#tab-skins").classList.contains("active")) loadSkinGallery();
});
$("#renameSkin").addEventListener("click", () => {
  const old = cfg.settings.skin, n = prompt("新名称：", old); if (!n || n === old || cfg.skins[n]) return;
  if (PRESET_THEME_BY_SKIN[old] || Object.values(cfg.custom_themes || {}).some((t) => t.skin === old)) {
    alert("主题专用皮肤的名称由主题管理；可在预设主题中重命名自定义主题。"); return;
  }
  cfg.skins[n] = cfg.skins[old]; delete cfg.skins[old];
  if (cfg.settings.skin === old) cfg.settings.skin = n;
  cfg.screens.forEach((s) => { if (s.skin === old) s.skin = n; });
  renderSkins(n); save(true);
  if ($("#tab-skins").classList.contains("active")) loadSkinGallery();
});
$("#delSkin").addEventListener("click", () => {
  const n = cfg.settings.skin;
  if (PRESET_THEME_BY_SKIN[n] || Object.values(cfg.custom_themes || {}).some((t) => t.skin === n)) {
    alert("主题专用皮肤不能单独删除；请删除对应自定义主题或恢复主题默认。"); return;
  }
  if (Object.keys(cfg.skins).length < 2 || !confirm(`确定删除皮肤“${n}”吗？`)) return;
  delete cfg.skins[n];
  const owner = activePresetTheme();
  const fallback = cfg.custom_themes?.[owner]?.skin || Object.keys(PRESET_THEME_BY_SKIN).find((key) => PRESET_THEME_BY_SKIN[key] === owner)
    || Object.keys(cfg.skins).find((key) => key !== n && !skinThemeOwner(key)) || Object.keys(cfg.skins)[0];
  cfg.settings.skin = fallback;
  cfg.screens.forEach((s) => { if (s.skin === n) delete s.skin; });
  renderSkins(fallback); renderScreens(); renderAll(); save(true);
  if ($("#tab-skins").classList.contains("active")) loadSkinGallery();
});

// ------------------------------------------------------------ mídia

function renderMedia() {
  const ul = $("#mediaList"); ul.innerHTML = "";
  media.forEach((m) => {
    const isVid = /\.(mp4|mkv|webm|mov|avi)$/i.test(m);
    ul.append(el("li", {}, isVid ? el("span", { class: "tag" }, "🎬") : el("img", { src: `/media/${encodeURIComponent(m)}` }),
      el("span", { class: "name", title: m }, m),
      el("button", { class: "danger", onclick: async () => {
        if (!confirm(`删除 ${m}？`)) return;
        media = (await api(`/api/media/delete?name=${encodeURIComponent(m)}`, "")).media; renderMedia(); renderProps();
      } }, "✕")));
  });
}
$("#refreshDevice").addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); loadDevice(); });
$("#upload").addEventListener("change", async (e) => {
  for (const f of e.target.files) {
    const r = await fetch(`/api/upload?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f }).then((r) => r.json());
    if (r.error) alert(`${f.name}: ${r.error}`); else media = r.media;
  }
  e.target.value = ""; renderMedia(); renderProps();
});

// ------------------------------------------------------------ galeria de skins e telas prontas

async function loadSkinGallery() {
  const box = $("#skinGallery"); box.innerHTML = "";
  const packs = await fetch("/api/skins").then((r) => r.json());
  const info = Object.fromEntries(packs.map((p) => [p.name, p]));
  const names = Object.keys(cfg.skins).filter((n) => !skinThemeOwner(n));
  if ($("#skinLibraryCount")) $("#skinLibraryCount").textContent = `${names.length} 套`;
  if (!names.length) { box.append(el("p", { class: "muted skinEmpty" }, "还没有通用皮肤。点击“另存为通用皮肤”即可创建。")); return; }
  names.forEach((n) => {
    const skin = cfg.skins[n] || {};
    const p = info[n] || { name: n, description: "自定义皮肤。" };
    const active = cfg.settings.skin === n;
    const swatches = el("div", { class: "skinCardSwatches" }, ...["bg1", "bg2", "accent", "accent2"].map((key) => {
      const dot = el("i", { title: SKIN_KEYS[key] }); dot.style.background = skin[key] || "#555"; return dot;
    }));
    box.append(el("article", { class: "skinCard" + (active ? " active" : "") }, swatches,
      el("div", { class: "skinCardText" }, el("b", {}, n), el("small", {}, p.description || "可跨主题复用的配色与字体。")),
      active ? el("span", { class: "skinInUse" }, "使用中") : el("button", { onclick: () => applyOrdinarySkin(n) }, "应用")));
  });
}

async function initLayouts() {
  const box = $("#addLayout"); box.innerHTML = "";
  themeCatalog = await fetch("/api/preset_themes").then((r) => r.json());
  updateCurrentThemeName();
  const list = themeCatalog;
  let customGroupOpen = false;
  const openCustomGroup = () => {
    if (customGroupOpen) return;
    customGroupOpen = true;
    box.append(el("div", { class: "themeGroupTitle" }, el("b", {}, "自定义主题"), el("small", {}, "AI 生成 · 复制屏幕 · 自由命名")));
  };
  list.forEach((l) => {
    if (l.custom) openCustomGroup();
    const isActive = activePresetTheme() === l.id;
    const apply = el("button", { class: "themeBtn", title: l.name + "\n" + (l.description || "") + "\n包含屏幕：" + l.screens.join("、"), onclick: async () => {
      await applyPresetTheme(l.id);
    } }, el("b", {}, l.name), el("small", {}, `${l.screens.length} 个屏幕`));
    const actions = [];
    if (l.custom) {
      actions.push(el("button", { class: "themeRename", title: "重命名自定义主题", onclick: async () => {
        const name = prompt("重命名自定义主题：", l.name); if (!name || !name.trim() || name.trim() === l.name) return;
        if (!(await flushPendingSave())) return;
        const before = JSON.stringify(cfg);
        const r = await fetch("/api/theme/custom/rename", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: l.id, name: name.trim() }) }).then((x) => x.json());
        if (r.error) return alert(r.error);
        undoStack.push(before); redoStack.length = 0; cfg = r.config; lastSaved = JSON.stringify(cfg);
        renderSkins(cfg.settings.skin); renderScreens(); await initLayouts(); renderAll();
      } }, "重命名"));
      actions.push(el("button", { class: "themeCopy", title: "从其他主题或自建屏幕复制到此处", onclick: async () => {
        if (activePresetTheme() !== l.id && !(await applyPresetTheme(l.id))) return;
        openCopyScreenModal(l.id);
      } }, "＋ 屏幕"));
      actions.push(el("button", { class: "themeDel danger", title: "删除自定义主题", onclick: async () => {
        if (!confirm(`确定删除自定义主题“${l.name}”吗？其中的自定义屏幕也会删除。`)) return;
        if (!(await flushPendingSave())) return;
        const before = JSON.stringify(cfg);
        const r = await fetch(`/api/theme/custom/delete?id=${encodeURIComponent(l.id)}`, { method: "POST" }).then((x) => x.json());
        if (r.error) return alert(r.error);
        undoStack.push(before); redoStack.length = 0;
        cfg = r.config; lastSaved = JSON.stringify(cfg);
        renderSkins(cfg.settings.skin); await initLayouts(); selectScreen(r.index);
      } }, "删除"));
    } else {
      actions.push(el("button", { class: "themeReset", title: "恢复此主题的默认皮肤和默认屏幕", onclick: async () => {
        if (!confirm(`确定将“${l.name}”恢复为默认设计吗？此主题的皮肤修改、控件调整和删除记录都会重置；其他主题、自定义主题和自建屏幕不受影响。`)) return;
        if (!(await flushPendingSave())) return;
        const before = JSON.stringify(cfg);
        const r = await fetch(`/api/theme/reset?id=${encodeURIComponent(l.id)}`, { method: "POST" }).then((x) => x.json());
        if (r.error) return alert(r.error);
        undoStack.push(before); redoStack.length = 0;
        cfg = r.config; lastSaved = JSON.stringify(cfg);
        renderSkins(cfg.settings.skin); await initLayouts(); selectScreen(r.index);
        if ($("#tab-skins").classList.contains("active")) loadSkinGallery();
      } }, "↺"));
    }
    const card = el("div", { class: "themeCard" + (l.custom ? " custom" : "") + (isActive ? " active" : "") }, apply);
    if (l.custom) card.append(el("div", { class: "themeActions" }, ...actions)); else card.append(...actions);
    box.append(card);
  });
  openCustomGroup();
  box.append(el("div", { class: "themeCard custom customAdd" },
    el("button", { class: "themeBtn", type: "button", title: "新建自定义主题，可继续从其他主题复制屏幕", onclick: createCustomTheme },
      el("b", {}, "＋ 自定义主题"), el("small", {}, "从当前主题复制起点，可收集其他屏幕"))));
  box.append(el("div", { class: "themeCard customAdd aiThemeAdd" },
    el("button", { class: "themeBtn", type: "button", title: "用自然语言生成自定义主题", onclick: openAiThemeModal },
      el("b", {}, "✦ AI 主题生成器"), el("small", {}, "描述风格，加入你的自定义主题"))));
}

async function createCustomTheme() {
  const name = prompt("新自定义主题名称（将从当前主题复制一份作为起点，之后可重命名并继续复制其他屏幕）：");
  if (!name || !name.trim()) return;
  if (!(await flushPendingSave())) return;
  const before = JSON.stringify(cfg);
  const r = await fetch("/api/theme/custom/save", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: name.trim() }) }).then((x) => x.json());
  if (r.error) return alert(r.error);
  undoStack.push(before); redoStack.length = 0;
  cfg = r.config; lastSaved = JSON.stringify(cfg);
  renderSkins(cfg.settings.skin); await initLayouts(); selectScreen(r.index);
}

function copyScreenOwnerLabel(owner) {
  if (!owner) return "自建屏幕";
  if (owner === "legacy") return "旧版预设（已停用）";
  return themeCatalog.find((t) => t.id === owner)?.name || cfg.custom_themes?.[owner]?.name || owner;
}

function updateCopyScreenCount() {
  const total = document.querySelectorAll("#copyScreenList input:checked").length;
  $("#copyScreenCount").textContent = `已选择 ${total} 个屏幕`;
  $("#copyScreenConfirm").disabled = !total;
}

function openCopyScreenModal(id) {
  const meta = cfg.custom_themes?.[id]; if (!meta) return;
  copyThemeId = id;
  $("#copyScreenTitle").textContent = `复制屏幕到「${meta.name}」`;
  const box = $("#copyScreenList"); box.innerHTML = "";
  const groups = new Map();
  cfg.screens.forEach((s, i) => {
    if (s.theme_id === id) return;
    const label = copyScreenOwnerLabel(s.theme_id);
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push([s, i]);
  });
  for (const [label, screens] of groups) {
    const group = el("section", { class: "copyGroup" }, el("b", {}, label));
    const grid = el("div", { class: "copyOptions" });
    screens.forEach(([s, i]) => {
      const input = el("input", { type: "checkbox", value: i });
      input.checked = i === sel;
      input.addEventListener("change", updateCopyScreenCount);
      const tags = [s.auto_on_music ? "音乐触发" : s.auto_on_game ? "游戏触发" : ""].filter(Boolean);
      grid.append(el("label", { class: "copyOption" }, input,
        el("span", {}, el("em", {}, s.name || `屏幕 ${i + 1}`), tags.length ? el("small", {}, tags.join(" · ")) : null)));
    });
    group.append(grid); box.append(group);
  }
  if (!box.children.length) box.append(el("p", { class: "muted" }, "没有可复制的其他屏幕。"));
  updateCopyScreenCount();
  $("#copyScreenModal").hidden = false;
}

function closeCopyScreenModal() {
  $("#copyScreenModal").hidden = true; $("#copyScreenList").innerHTML = ""; copyThemeId = null;
}

$("#copyScreenAll")?.addEventListener("click", () => {
  document.querySelectorAll("#copyScreenList input").forEach((i) => { i.checked = true; }); updateCopyScreenCount();
});
$("#copyScreenClear")?.addEventListener("click", () => {
  document.querySelectorAll("#copyScreenList input").forEach((i) => { i.checked = false; }); updateCopyScreenCount();
});
$("#copyScreenClose")?.addEventListener("click", closeCopyScreenModal);
$("#copyScreenCancel")?.addEventListener("click", closeCopyScreenModal);
$("#copyScreenModal")?.addEventListener("click", (e) => { if (e.target.id === "copyScreenModal") closeCopyScreenModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#copyScreenModal").hidden) closeCopyScreenModal(); });
$("#copyScreenConfirm")?.addEventListener("click", async () => {
  if (!copyThemeId) return;
  const screens = [...document.querySelectorAll("#copyScreenList input:checked")].map((i) => Number(i.value));
  if (!screens.length) return;
  if (!(await flushPendingSave())) return;
  const before = JSON.stringify(cfg), targetId = copyThemeId;
  const r = await fetch("/api/theme/custom/copy_screen", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id: targetId, screens }) }).then((x) => x.json());
  if (r.error) return alert(r.error);
  undoStack.push(before); redoStack.length = 0; cfg = r.config; lastSaved = JSON.stringify(cfg);
  closeCopyScreenModal(); renderSkins(cfg.settings.skin); renderScreens(); await initLayouts(); selectScreen(r.index);
  if ($("#tab-skins").classList.contains("active")) loadSkinGallery();
});

// ------------------------------------------------------------ memória 屏幕原有

async function loadDevice() {
  const box = $("#deviceInfo"); box.textContent = "正在读取屏幕内存…";
  const r = await fetch("/api/device").then((x) => x.json());
  renderDevice(r);
}

function renderDevice(r) {
  lastDeviceInfo = r;
  const box = $("#deviceInfo"); box.innerHTML = "";
  if (r.error) { box.append(el("p", { class: "warn" }, r.error)); return; }
  const pct = r.total_kb ? Math.round((r.used_kb / r.total_kb) * 100) : 0;
  const storeName = r.store === "sd" ? "MicroSD 卡（TF 卡）" : "副屏内部存储";
  const fmtSize = (kb) => kb >= 1048576 ? `${(kb / 1048576).toFixed(2)} GB` : `${(kb / 1024).toFixed(1)} MB`;
  box.append(el("p", {}, `${storeName} · 可用 ${fmtSize(r.free_kb)} / 共 ${fmtSize(r.total_kb)}（已使用 ${pct}%）`));
  if (r.store === "sd" && r.flash_kb?.[0]) box.append(el("p", { class: "muted smallNote" }, `内部 Flash ${fmtSize(r.flash_kb[0])} 仍保留系统/原有文件；新视频写入 MicroSD 卡。`));
  const bar = el("div", { class: "meter" }, el("div", { style: `width:${pct}%` }));
  box.append(bar);
  const ul = el("ul", { class: "list" });
  r.files.forEach((f) => {
    const ours = r.ours.includes(f);
    ul.append(el("li", {}, el("span", { class: "name", title: f }, f),
      el("span", { class: "tag" }, `${((r.sizes?.[f] || 0) / 1048576).toFixed(1)} MB · ${ours ? "本应用上传" : "屏幕原有"}`),
      el("button", { class: "danger", title: "从屏幕内存删除", onclick: async () => {
        const msg = ours ? `从屏幕内存删除 ${f}？（应用需要时会重新发送）`
          : `${f} 不是由本应用上传的（可能是出厂视频）。仍要删除吗？此操作无法撤销。`;
        if (!confirm(msg)) return;
        renderDevice(await fetch(`/api/device/delete?name=${encodeURIComponent(f)}`, { method: "POST" }).then((x) => x.json()));
      } }, "✕")));
  });
  box.append(ul);
  renderWallpaperSection();
}

function renderWallpaperSection() {
  const list = $("#wallpaperList"), state = $("#wallpaperState"); if (!list || !state) return;
  const r = lastDeviceInfo;
  state.textContent = wallpaperActive ? `正在由副屏硬件播放：${wallpaperActive}（监控轮播已暂停）` : wallpaperError ? `播放失败：${wallpaperError}` : (r?.store === "sd" ? "动态壁纸将使用 MicroSD 卡中的视频。" : "未检测到存储卡，将使用副屏内部存储。");
  state.className = wallpaperActive ? "wpOn" : wallpaperError ? "warn" : "muted";
  list.innerHTML = "";
  if (!r || r.error) return;
  if (!r.files.length) { list.append(el("p", { class: "muted wpEmpty" }, "卡内暂无视频。可点击上方“导入视频并设为壁纸”，或先用“副屏流畅视频”屏幕上传。")); return; }
  r.files.forEach((f) => {
    const running = wallpaperActive === f;
    list.append(el("div", { class: "wpItem" + (running ? " active" : "") }, el("div", {}, el("b", { title: f }, f), el("small", {}, `${((r.sizes?.[f] || 0) / 1048576).toFixed(2)} MB`)),
      el("button", { class: running ? "wpRunning" : "", onclick: async () => {
        const out = await api(`/api/wallpaper/play?name=${encodeURIComponent(f)}`, "");
        if (out.error) { alert(out.error); return; }
        wallpaperActive = f; wallpaperError = ""; renderWallpaperSection(); pollStatus();
      } }, running ? "播放中" : "设为动态壁纸")));
  });
}

$("#wallpaperStop")?.addEventListener("click", async () => {
  await api("/api/wallpaper/stop", ""); wallpaperActive = ""; wallpaperError = ""; renderWallpaperSection(); pollStatus();
});
$("#wallpaperUpload")?.addEventListener("change", async (e) => {
  const f = e.target.files[0]; if (!f) return;
  const state = $("#wallpaperState"); state.className = "muted"; state.textContent = "正在上传到媒体库…";
  try {
    const up = await fetch(`/api/upload?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f }).then((x) => x.json());
    if (up.error) throw new Error(up.error); media = up.media; renderMedia();
    state.textContent = "正在转换并写入副屏存储卡，请勿关闭页面…";
    const out = await api(`/api/wallpaper/install?name=${encodeURIComponent(f.name)}`, "");
    if (out.error) throw new Error(out.error);
    wallpaperActive = out.name; wallpaperError = ""; await loadDevice(); pollStatus();
  } catch (err) { wallpaperError = err.message || String(err); state.className = "warn"; state.textContent = wallpaperError; }
  e.target.value = "";
});

// ------------------------------------------------------------ cabeçalho e ajustes

function populateNeteaseTargets() {
  const select = $("#neteaseAutoScreen");
  if (!select) return;
  const wanted = cfg.settings.netease_auto_screen || "";
  select.replaceChildren(el("option", { value: "" }, "自动选择当前主题的音乐屏"));
  cfg.screens.forEach((s) => {
    if (!s.enabled || s.kind === "device_video") return;
    if (!isMusicScreen(s)) return;
    select.append(el("option", { value: s.preset_id || "" }, s.name || "音乐屏"));
  });
  select.value = [...select.options].some((o) => o.value === wanted) ? wanted : "";
}

function populateGameTargets() {
  const select = $("#gameAutoScreen");
  if (!select) return;
  const wanted = cfg.settings.game_auto_screen || "";
  select.replaceChildren(el("option", { value: "" }, "自动选择带游戏标记的屏幕"));
  cfg.screens.forEach((s, i) => {
    if (!s.enabled || s.kind === "device_video") return;
    select.append(el("option", { value: s.preset_id || `index:${i}` }, s.name || `屏幕 ${i + 1}`));
  });
  select.value = [...select.options].some((o) => o.value === wanted) ? wanted : "";
}

function bindSettings() {
  const bind = (id, key, conv = (v) => v, ev = "change") => {
    const e = $(id);
    if (e.type === "checkbox") e.checked = !!cfg.settings[key]; else e.value = cfg.settings[key] ?? "";
    e.addEventListener(ev, () => { cfg.settings[key] = e.type === "checkbox" ? e.checked : conv(e.value); save(); });
  };
  bind("#brightness", "brightness", Number, "input");
  bind("#city", "city");
  bind("#carousel", "carousel");
  bind("#transition", "transition");
  bind("#autostart", "autostart");
  bind("#port", "port");
  bind("#ffmpeg", "ffmpeg");
  bind("#lhm", "lhm_url");
  bind("#sceneAuto", "scene_auto_enabled");
  populateGameTargets();
  bind("#gameAutoScreen", "game_auto_screen");
  bind("#neteaseAuto", "netease_auto_enabled");
  populateNeteaseTargets();
  bind("#neteaseAutoScreen", "netease_auto_screen");
  bind("#lyricSyncOffset", "lyric_sync_offset_ms", Number, "input");
  bind("#hourlyChimeSeconds", "hourly_chime_seconds", Number, "input");
  bind("#systemAlertsEnabled", "system_alerts_enabled");
  bind("#alertCpuTemp", "alert_cpu_temp", Number, "input");
  bind("#alertGpuTemp", "alert_gpu_temp", Number, "input");
  bind("#alertMemoryPercent", "alert_memory_percent", Number, "input");
  bind("#alertVramPercent", "alert_vram_percent", Number, "input");
  bind("#alertDiskFreePercent", "alert_disk_free_percent", Number, "input");
  bind("#alertBatteryPercent", "alert_battery_percent", Number, "input");
  bind("#alertDurationSeconds", "alert_duration_seconds", Number, "input");
  bind("#alertCooldownMinutes", "alert_cooldown_minutes", Number, "input");
  bind("#alertNetworkDisconnect", "alert_network_disconnect");
  bind("#aiEndpoint", "ai_endpoint");
  bind("#aiModel", "ai_model");
  bind("#aiApiKey", "ai_api_key");
  syncSettingsControls();
  $("#brightness").addEventListener("input", syncSettingsControls);
  $("#sceneAuto").addEventListener("change", syncSettingsControls);
  $("#neteaseAuto").addEventListener("change", syncSettingsControls);
  $("#carousel").addEventListener("change", syncSettingsControls);
  $("#hourlyChime").addEventListener("change", (e) => {
    cfg.settings.hourly_chime = e.target.checked ? "global" : "off";
    syncSettingsControls();
    save();
  });
  $("#lyricSyncOffset").addEventListener("input", syncSettingsControls);
  $("#hourlyChimeSeconds").addEventListener("input", syncSettingsControls);
  $("#alertDurationSeconds").addEventListener("input", syncSettingsControls);
  $("#alertCooldownMinutes").addEventListener("input", syncSettingsControls);
  $("#systemAlertTest").addEventListener("click", async () => {
    const state = $("#systemAlertState");
    try {
      const r = await fetch("/api/system_alerts/test", { method: "POST" }).then((x) => x.json());
      if (r.error) throw new Error(r.error);
      state.textContent = `测试警报已发送到副屏，持续 ${r.seconds || 8} 秒…`;
    } catch (e) { state.textContent = `测试失败：${e.message || e}`; }
  });
  $("#lyricSyncReset").addEventListener("click", () => {
    cfg.settings.lyric_sync_offset_ms = 0;
    syncSettingsControls();
    save(true);
  });
  $("#orientation").addEventListener("change", async (e) => {
    const previous = cfg.settings.orientation, next = e.target.value;
    if (next === previous) return;
    clearTimeout(saveTimer); saveTimer = null;
    const before = JSON.stringify(cfg);
    cfg.settings.orientation = next;
    $("#saveState").textContent = next.startsWith("portrait") ? "正在重排竖屏…" : "正在恢复横屏…";
    try {
      const r = await api("/api/config", cfg);
      if (!r.ok || !r.config) throw new Error("布局保存失败");
      undoStack.push(before); if (undoStack.length > 100) undoStack.shift(); redoStack.length = 0;
      cfg = r.config; lastSaved = JSON.stringify(cfg);
      sel = Math.min(sel, cfg.screens.length - 1);
      if (selW != null && selW >= (screen()?.widgets.length || 0)) selW = null;
      $("#saveState").textContent = "已保存 ✓";
      renderSkins(); renderScreens(); renderAll();
    } catch {
      cfg.settings.orientation = previous; e.target.value = previous;
      $("#saveState").textContent = "布局切换失败";
    }
  });
}

function syncSettingsControls() {
  const st = cfg.settings;
  populateGameTargets();
  populateNeteaseTargets();
  for (const [id, key] of [["#brightness", "brightness"], ["#orientation", "orientation"], ["#city", "city"], ["#carousel", "carousel"],
    ["#transition", "transition"], ["#autostart", "autostart"], ["#port", "port"], ["#ffmpeg", "ffmpeg"], ["#lhm", "lhm_url"],
    ["#sceneAuto", "scene_auto_enabled"], ["#gameAutoScreen", "game_auto_screen"], ["#neteaseAuto", "netease_auto_enabled"], ["#neteaseAutoScreen", "netease_auto_screen"],
    ["#systemAlertsEnabled", "system_alerts_enabled"], ["#alertMemoryPercent", "alert_memory_percent"], ["#alertVramPercent", "alert_vram_percent"], ["#alertDiskFreePercent", "alert_disk_free_percent"], ["#alertBatteryPercent", "alert_battery_percent"], ["#alertDurationSeconds", "alert_duration_seconds"], ["#alertCooldownMinutes", "alert_cooldown_minutes"], ["#alertNetworkDisconnect", "alert_network_disconnect"], ["#aiEndpoint", "ai_endpoint"], ["#aiModel", "ai_model"], ["#aiApiKey", "ai_api_key"]]) {
    const e = $(id); if (!e) continue;
    if (e.type === "checkbox") e.checked = !!st[key]; else e.value = st[key] ?? "";
  }
  $("#gameAutoScreen").disabled = !st.scene_auto_enabled;
  $("#neteaseAutoScreen").disabled = !st.netease_auto_enabled;
  $("#brightnessVal").textContent = `${st.brightness}%`;
  if ($("#hourlyChime")) $("#hourlyChime").checked = st.hourly_chime !== "off";
  const chimeSeconds = Math.max(2, Math.min(60, Number(st.hourly_chime_seconds) || 5));
  if ($("#hourlyChimeSeconds")) $("#hourlyChimeSeconds").value = chimeSeconds;
  if ($("#chimeDurationVal")) $("#chimeDurationVal").textContent = `${chimeSeconds} 秒`;
  if ($("#chimeDurationText")) $("#chimeDurationText").textContent = `${chimeSeconds} 秒`;
  const alertSeconds = Math.max(3, Math.min(60, Number(st.alert_duration_seconds) || 10));
  if ($("#alertDurationVal")) $("#alertDurationVal").textContent = `${alertSeconds} 秒`;
  const cooldownMinutes = Math.max(1, Math.min(180, Number(st.alert_cooldown_minutes) || 30));
  if ($("#alertCooldownVal")) $("#alertCooldownVal").textContent = `${cooldownMinutes} 分钟`;
  for (const [id, key] of [["#alertCpuTemp", "alert_cpu_temp"], ["#alertGpuTemp", "alert_gpu_temp"]]) {
    const value = Number(st[key]) || 0;
    if ($(id) && value > 0) $(id).value = value;
  }
  const lyricOffset = Math.max(-2000, Math.min(2000, Number(st.lyric_sync_offset_ms) || 0));
  if ($("#lyricSyncOffset")) $("#lyricSyncOffset").value = lyricOffset;
  if ($("#lyricSyncVal")) $("#lyricSyncVal").textContent = lyricOffset > 0 ? `提前 ${lyricOffset} ms` : lyricOffset < 0 ? `延后 ${Math.abs(lyricOffset)} ms` : "0 ms";
  const carouselSwitch = $("#carousel")?.closest(".quickSwitch");
  if (carouselSwitch) { carouselSwitch.classList.toggle("on", !!st.carousel); carouselSwitch.querySelector("i").textContent = st.carousel ? "已开启" : "已暂停"; }
  const enabledTriggers = Number(!!st.scene_auto_enabled) + Number(!!st.netease_auto_enabled);
  if ($("#triggerSummary")) $("#triggerSummary").textContent = enabledTriggers === 2 ? "全部开启" : enabledTriggers === 1 ? "已开启 1 项" : "已关闭";
}

function openAiThemeModal() {
  const modal = $("#aiThemeModal"); if (!modal) return;
  modal.hidden = false;
  if (!aiProposal) {
    $("#aiThemeProposal").hidden = true; $("#aiCancelProposal").hidden = true;
    $("#aiThemeState").className = "muted"; $("#aiThemeState").textContent = "尚未生成。AI 只提出配色与版式方案，不直接写入配置。";
  }
  modal.scrollTop = 0;
  setTimeout(() => ($("#aiEndpoint").value.trim() ? $("#aiThemePrompt") : $("#aiEndpoint"))?.focus(), 40);
}
function closeAiThemeModal() { const modal = $("#aiThemeModal"); if (modal) modal.hidden = true; }
$("#aiThemeClose")?.addEventListener("click", closeAiThemeModal);
$("#aiThemeModal")?.addEventListener("click", (e) => { if (e.target.id === "aiThemeModal") closeAiThemeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#aiThemeModal").hidden) closeAiThemeModal(); });
const syncAiPromptCount = () => { if ($("#aiPromptCount")) $("#aiPromptCount").textContent = String($("#aiThemePrompt").value.length); };
$("#aiThemePrompt")?.addEventListener("input", syncAiPromptCount);
syncAiPromptCount();
$("#aiGenerateTheme")?.addEventListener("click", async () => {
  const state = $("#aiThemeState"), button = $("#aiGenerateTheme");
  const prompt = ($("#aiThemePrompt").value || "").trim();
  if (prompt.length < 4) { state.className = "warn"; state.textContent = "请先输入至少 4 个字的主题描述。"; return; }
  if (!(await flushPendingSave())) { state.className = "warn"; state.textContent = "连接设置保存失败，请稍后重试。"; return; }
  aiProposal = null; $("#aiThemeProposal").hidden = true; $("#aiCancelProposal").hidden = true;
  button.disabled = true; state.className = "muted"; state.textContent = "AI 正在构思主题与配色，请稍候…";
  try {
    const r = await fetch("/api/ai/theme/generate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ prompt }) }).then((x) => x.json());
    if (r.error) throw new Error(r.error);
    aiProposal = r.proposal;
    $("#aiProposalName").textContent = aiProposal.name;
    $("#aiProposalDesc").textContent = aiProposal.description;
    const swatches = $("#aiProposalSwatches"); swatches.innerHTML = "";
    for (const key of ["bg1", "bg2", "accent", "accent2"]) { const dot = el("i", { title: key }); dot.style.background = aiProposal.palette[key]; swatches.append(dot); }
    const base = themeCatalog.find((x) => x.id === aiProposal.base_theme)?.name || aiProposal.base_theme;
    $("#aiProposalMeta").textContent = `基础版式：${base} · 标题字体：${aiProposal.font_title} · 数字字体：${aiProposal.font_num}${aiProposal.effect_style ? " · 追加动态：" + aiProposal.effect_style : ""}`;
    $("#aiThemeProposal").hidden = false; $("#aiCancelProposal").hidden = false;
    state.className = "muted"; state.textContent = "提案已通过色值、字体与效果白名单校验，确认配色与版式后再应用。";
    requestAnimationFrame(() => $("#aiThemeProposal").scrollIntoView({ block: "nearest", behavior: "smooth" }));
  } catch (e) { state.className = "warn"; state.textContent = `生成失败：${e.message || e}`; }
  finally { button.disabled = false; }
});
$("#aiCancelProposal")?.addEventListener("click", () => {
  aiProposal = null; $("#aiThemeProposal").hidden = true; $("#aiCancelProposal").hidden = true;
  $("#aiThemeState").className = "muted"; $("#aiThemeState").textContent = "已取消提案，配置未改动。";
});
$("#aiApplyTheme")?.addEventListener("click", async () => {
  if (!aiProposal) return;
  const state = $("#aiThemeState"), button = $("#aiApplyTheme");
  button.disabled = true; state.textContent = "正在创建自定义主题与全套屏幕…";
  try {
    const before = JSON.stringify(cfg);
    const r = await fetch("/api/ai/theme/apply", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(aiProposal) }).then((x) => x.json());
    if (r.error) throw new Error(r.error);
    undoStack.push(before); if (undoStack.length > 100) undoStack.shift(); redoStack.length = 0;
    cfg = r.config; lastSaved = JSON.stringify(cfg); aiProposal = null;
    $("#aiThemeProposal").hidden = true; $("#aiCancelProposal").hidden = true;
    renderSkins(cfg.settings.skin); renderScreens(); await initLayouts(); selectScreen(r.index); renderAll();
    closeAiThemeModal();
  } catch (e) { state.className = "warn"; state.textContent = `应用失败：${e.message || e}`; }
  finally { button.disabled = false; }
});

$("#exportConfig")?.addEventListener("click", async () => {
  const state = $("#backupState"); state.className = "muted"; state.textContent = "正在生成配置备份…";
  try {
    const data = await fetch("/api/config/export").then((r) => r.json());
    if (data.format !== "turzx-studio-backup") throw new Error("导出数据格式异常");
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
    const d = new Date(), pad = (n) => String(n).padStart(2, "0");
    const filename = `TURZX-屏境-配置备份-${d.getFullYear()}${pad(d.getMonth()+1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}.json`;
    const url = URL.createObjectURL(blob), a = el("a", { href: url, download: filename }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1500);
    const c = data.config; state.className = "muted"; state.textContent = `已导出：${filename}（${c.screens.length} 个屏幕、${Object.keys(c.skins).length} 套皮肤、${Object.keys(c.custom_themes || {}).length} 个自定义主题）`;
  } catch (e) { state.className = "warn"; state.textContent = `导出失败：${e.message || e}`; }
});
$("#importConfig")?.addEventListener("change", async (e) => {
  const file = e.target.files[0], state = $("#backupState"); if (!file) return;
  try {
    const text = await file.text(); let data;
    try { data = JSON.parse(text); } catch { throw new Error("文件不是有效的 JSON 备份"); }
    const imported = data?.format === "turzx-studio-backup" ? data.config : data;
    if (!imported?.settings || !imported?.skins || !Array.isArray(imported?.screens)) throw new Error("备份文件结构不完整");
    if (!confirm(`确定导入“${file.name}”吗？\n\n将恢复 ${imported.screens.length} 个屏幕、${Object.keys(imported.skins).length} 套皮肤、${Object.keys(imported.custom_themes || {}).length} 个自定义主题。\n当前配置会先自动备份，本机串口、ffmpeg、温度源与开机启动设置保持不变。`)) { e.target.value = ""; return; }
    clearTimeout(saveTimer); saveTimer = null; const before = JSON.stringify(cfg); state.className = "muted"; state.textContent = "正在校验并恢复配置…";
    const res = await fetch("/api/config/import", { method: "POST", headers: { "Content-Type": "application/json" }, body: text }); const r = await res.json();
    if (!res.ok || r.error || !r.config) throw new Error(r.error || "导入失败");
    undoStack.push(before); if (undoStack.length > 100) undoStack.shift(); redoStack.length = 0;
    cfg = r.config; lastSaved = JSON.stringify(cfg); sel = Math.max(0, Math.min(sel, cfg.screens.length - 1)); selW = null;
    syncSettingsControls(); renderSkins(cfg.settings.skin); renderScreens(); renderAll(); await initLayouts();
    if ($("#tab-skins").classList.contains("active")) loadSkinGallery(); pollStatus();
    state.className = "wpOn"; state.textContent = `导入成功：${r.summary.screens} 个屏幕、${r.summary.skins} 套皮肤、${r.summary.custom_themes} 个自定义主题。导入前的配置已备份为 ${r.backup}。`;
  } catch (err) { state.className = "warn"; state.textContent = `导入失败：${err.message || err}`; }
  e.target.value = "";
});


window.addEventListener("beforeunload", () => {
  if (!saveTimer) return;
  clearTimeout(saveTimer); saveTimer = null;
  try { fetch("/api/config", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cfg), keepalive: true }); } catch {}
});
function renderCatalog() {
  const t = $("#catalog"); t.innerHTML = "";
  const query = String($("#catalogSearch")?.value || "").trim().toLowerCase();
  const canInsert = widget()?.type === "text";
  for (const [k, d] of Object.entries(catalog)) {
    const v = values[k];
    const hasExample = Object.prototype.hasOwnProperty.call(EXAMPLE_VALUES, k);
    const shown = hasExample ? (editorValues[k] ?? EXAMPLE_VALUES[k]) : (v === undefined || v === null || v === "" || v === "—" ? variableChineseName(k) : v);
    const searchable = `${k} ${d} ${variableChineseName(k)} ${shown}`.toLowerCase();
    if (query && !query.split(/\s+/).every((word) => searchable.includes(word))) continue;
    t.append(el("tr", {}, el("td", { title: "点击复制", onclick: () => navigator.clipboard?.writeText(`{${k}}`) }, `{${k}}`),
      el("td", {}, d), el("td", { title: hasExample ? "网页编辑示例值（副屏和实时画面仍使用真实读数）" : null }, String(shown)),
      el("td", {}, el("button", { class: "catalogAction", title: canInsert ? "追加到当前文本控件" : "复制变量",
        onclick: (e) => { e.stopPropagation(); if (canInsert) { const w = widget(); w.text = `${w.text || ""}{${k}}`; save(true); } else navigator.clipboard?.writeText(`{${k}}`); } }, canInsert ? "插入" : "复制"))));
  }
  if (!t.children.length) t.append(el("tr", {}, el("td", { colspan: "4", class: "catalogEmpty" }, "没有匹配的数据项")));
}

$("#catalogSearch")?.addEventListener("input", renderCatalog);

$("#addScreen").addEventListener("click", () => {
  const mode = orientationMode(cfg.settings.orientation);
  cfg.screens.push({ name: `屏幕 ${cfg.screens.length + 1}`, duration: 15, enabled: true,
    _layout_mode: mode, _layouts: { [mode]: { widgets: [] } },
    background: { type: "gradient", color1: "$bg1", color2: "$bg2", direction: "diagonal" }, widgets: [] });
  selectScreen(cfg.screens.length - 1); save();
});
$("#dupScreen").addEventListener("click", () => {
  const c = structuredClone(screen()); c.name += "（副本）";
  cfg.screens.splice(sel + 1, 0, c); selectScreen(sel + 1); save();
});
$("#delScreen").addEventListener("click", () => {
  if (cfg.screens.length < 2 || !confirm(`确定删除屏幕“${screen().name}”吗？`)) return;
  const removed = screen();
  if (isPresetThemeOwner(removed.theme_id) && removed.preset_id) {
    cfg.settings.theme_deleted ||= {};
    const ids = cfg.settings.theme_deleted[removed.theme_id] ||= [];
    if (!ids.includes(removed.preset_id)) ids.push(removed.preset_id);
  }
  const removedIndex = sel;
  cfg.screens.splice(removedIndex, 1);
  const visibleIndices = cfg.screens.map((s, i) => visibleScreen(s) ? i : -1).filter((i) => i >= 0);
  const next = visibleIndices.find((i) => i >= Math.min(removedIndex, cfg.screens.length - 1))
    ?? visibleIndices[visibleIndices.length - 1] ?? 0;
  selectScreen(next); save();
});
const moveScreen = (d) => {
  const j = sel + d; if (j < 0 || j >= cfg.screens.length) return;
  [cfg.screens[sel], cfg.screens[j]] = [cfg.screens[j], cfg.screens[sel]]; selectScreen(j); save();
};
function syncRenameScreenCount() {
  if ($("#renameScreenCount")) $("#renameScreenCount").textContent = String(Array.from($("#renameScreenInput").value).length);
}
function closeRenameScreenModal() { const m = $("#renameScreenModal"); if (m) m.hidden = true; }
function openRenameScreenModal() {
  const s = screen(), modal = $("#renameScreenModal"); if (!s || !modal) return;
  $("#renameScreenInput").value = String(s.name || `屏幕 ${sel + 1}`);
  $("#renameScreenError").hidden = true;
  modal.hidden = false; syncRenameScreenCount();
  setTimeout(() => { const input = $("#renameScreenInput"); input.focus(); input.select(); }, 40);
}
function submitRenameScreen() {
  const s = screen(), input = $("#renameScreenInput"), error = $("#renameScreenError"); if (!s) return;
  const oldName = String(s.name || `屏幕 ${sel + 1}`).trim();
  const name = input.value.replace(/\s+/g, " ").trim();
  const invalid = !name ? "屏幕名称不能为空。" : Array.from(name).length > 32 ? "屏幕名称最多 32 个字符。" : "";
  if (invalid) { error.textContent = invalid; error.hidden = false; input.focus(); return; }
  if (name === oldName && s.name === name) { closeRenameScreenModal(); return; }
  s.name = name; closeRenameScreenModal(); save(); renderScreens(); renderAll(); initLayouts();
}
$("#renameScreen").addEventListener("click", openRenameScreenModal);
$("#renameScreenInput").addEventListener("input", () => { $("#renameScreenError").hidden = true; syncRenameScreenCount(); });
$("#renameScreenInput").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); submitRenameScreen(); } });
$("#renameScreenConfirm").addEventListener("click", submitRenameScreen);
$("#renameScreenCancel").addEventListener("click", closeRenameScreenModal);
$("#renameScreenClose").addEventListener("click", closeRenameScreenModal);
$("#renameScreenModal").addEventListener("click", (e) => { if (e.target.id === "renameScreenModal") closeRenameScreenModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("#renameScreenModal").hidden) closeRenameScreenModal(); });
syncRenameScreenCount();
$("#upScreen").addEventListener("click", () => moveScreen(-1));
$("#downScreen").addEventListener("click", () => moveScreen(1));
$("#pinScreen").addEventListener("click", async () => {
  const pinned = $("#pinScreen").dataset.pinned === "1";
  await api("/api/control", pinned ? { action: "unpin" } : { action: "pin", index: sel });
  pollStatus();
});
$("#prevScreen").addEventListener("click", () => api("/api/control", { action: "prev" }).then(pollStatus));
$("#nextScreen").addEventListener("click", () => api("/api/control", { action: "next" }).then(pollStatus));
$("#bootScreen").addEventListener("change", async (e) => {
  const on = e.target.checked;
  if (on && !confirm("创建 Windows 计划任务，在启动阶段（登录前）点亮副屏吗？" +
      "该任务以 SYSTEM 身份运行，并在 TURZX 屏境打开后自动退出。如果应用没有管理员权限，" +
      "Windows 会请求授权。")) { e.target.checked = false; return; }
  const r = await fetch(`/api/boot_screen?on=${on ? 1 : 0}`, { method: "POST" }).then((x) => x.json()).catch(() => ({}));
  if (r.error) { alert(r.error); e.target.checked = !on; }
});
$("#liveView").addEventListener("change", (e) => { $("#overlay").classList.toggle("live", e.target.checked); refreshPreview(); });
$("#showGrid").addEventListener("change", (e) => $("#overlay").classList.toggle("grid", e.target.checked));

document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".tabs button, .tab").forEach((x) => x.classList.remove("active"));
  b.classList.add("active"); $(`#tab-${b.dataset.tab}`).classList.add("active");
  document.body.dataset.workspace = b.dataset.tab;
  if (b.dataset.tab === "settings") renderCatalog();
  if (b.dataset.tab === "media") loadDevice();
  if (b.dataset.tab === "skins") loadSkinGallery();
}));

document.addEventListener("keydown", (e) => {
  if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
  if (e.ctrlKey && e.key.toLowerCase() === "z" && undoStack.length) { e.preventDefault(); undoEdit(); return; }
  if (e.ctrlKey && e.key.toLowerCase() === "y" && redoStack.length) { e.preventDefault(); redoEdit(); return; }
  const w = widget(); if (!w) return;
  const step = e.shiftKey ? 10 : 1;
  const moves = { ArrowLeft: ["x", -step], ArrowRight: ["x", step], ArrowUp: ["y", -step], ArrowDown: ["y", step] };
  if (moves[e.key]) { e.preventDefault(); const [k, d] = moves[e.key]; w[k] += d; save(true); }
  else if (e.key === "Delete") delWidget();
  else if (e.key.toLowerCase() === "d" && e.ctrlKey) { e.preventDefault(); dupWidget(); }
  else if (e.key === "Escape") { selW = null; renderOverlay(); renderLayers(); renderProps(); }
});

// ------------------------------------------------------------ fontes de dados (Afterburner / RivaTuner)

let bannerDismissed = false;
try { bannerDismissed = localStorage.getItem("abBanner") === "off"; } catch {}
$("#abDismiss").addEventListener("click", () => {
  bannerDismissed = true; $("#abBanner").hidden = true;
  try { localStorage.setItem("abBanner", "off"); } catch {}
});

async function setAdminMode(on) {
  const msg = on
    ? "要测量所有游戏的 FPS（包括 CS2），TURZX 屏境需要以管理员身份运行，" +
      "与官方 TURZX 应用相同。\n\nWindows 只会请求一次权限。之后程序会在开机时以管理员身份启动，" +
      "无需再次询问，并会立即重启。\n\n是否继续？"
    : "停用管理员模式？Windows 会请求权限以移除计划任务。";
  if (!confirm(msg)) return;
  const r = await fetch(`/api/admin_mode?on=${on ? 1 : 0}`, { method: "POST" }).then((x) => x.json()).catch(() => ({}));
  if (r.error) alert(r.error);
  pollStatus();
}

function renderSources(v, st = {}) {
  const ab = !!v.afterburner, rt = !!v.rtss, pm = v.presentmon === "PresentMon";
  $("#abBanner").hidden = ab || bannerDismissed;
  const line = (ok, name, okText, badText) =>
    el("p", {}, el("span", { class: ok ? "ok" : "bad" }, ok ? "✓ " : "✗ "), el("b", {}, name), " — ", ok ? okText : badText);
  const box = $("#sources"); box.innerHTML = "";
  let pmLine;
  if (pm) pmLine = line(true, "PresentMon", "运行中：可测量所有游戏的 FPS，包括 CS2。", "");
  else if (st.admin_pending) pmLine = el("p", {}, "⏳ ", el("b", {}, "PresentMon"),
    " — 正在等待 Windows 授权。若没有弹出窗口，请查看任务栏中闪烁的图标。");
  else pmLine = el("p", {}, el("span", { class: "bad" }, "✗ "), el("b", {}, "PresentMon"),
    st.admin_task ? " — 管理员模式已启用，请重新启动 TURZX 屏境。" :
      " — 未启用：需要管理员模式才能测量 CS2 等游戏。",
    st.admin_task ? null : el("button", { onclick: () => setAdminMode(true) }, "启用全游戏 FPS 测量"),
    st.admin_error ? el("span", { class: "bad" }, " " + st.admin_error) : null);
  box.append(
    pmLine,
    line(ab, "MSI Afterburner", "已连接：可提供 CPU 温度和完整 GPU 数据。",
      "未找到。未运行时无法显示 CPU 温度，AMD/Intel GPU 也会缺少数据。"),
    line(rt, "RivaTuner Statistics Server", "运行中：作为备用 FPS 数据源（适用于支持 RivaTuner 的游戏）。",
      "未找到（备用 FPS 数据源）。"),
    st.admin_task ? el("p", {}, "管理员模式已启用。",
      el("button", { onclick: () => setAdminMode(false) }, "停用")) : null,
    el("p", {}, `当前 FPS：${v.fps} ${v.fps_app ? "(" + v.fps_app + ")" : ""} ${v.fps_source ? "· 来源：" + v.fps_source : ""}`),
    el("p", {}, "提示：请让 Afterburner 和 RivaTuner 随 Windows 启动；RivaTuner 必须在游戏启动前运行。",
      "在 Afterburner 的“设置 → 监控”中勾选 \"CPU temperature\"、",
      "\"CPU power\" 和 \"Framerate\"。CS2 等游戏会阻止 RivaTuner 注入，此时 FPS 由 PresentMon 提供。"),
    el("p", {}, el("a", { href: "https://www.msi.com/Landing/afterburner/graphics-cards", target: "_blank" },
      "下载 MSI Afterburner（微星官网）")));
}

// ------------------------------------------------------------ status ao vivo

async function pollStatus() {
  try {
    const r = await api("/api/status");
    values = r.values;
    if ($("#systemAlertSummary")) {
      const enabled = cfg?.settings?.system_alerts_enabled !== false;
      const current = r.status.system_alert_current || "", active = r.status.system_alerts_active || "";
      $("#systemAlertSummary").textContent = !enabled ? "已关闭 · 不监控硬件阈值" : current ? `警报显示中 · ${current}` : active ? `异常：${active}` : "运行正常 · 未触发警报";
      $(".alertCenterCard")?.classList.toggle("alerting", !!(enabled && (current || active)));
      const limits = r.status.system_alert_limits || {};
      if ($("#alertCpuTemp") && Number(cfg.settings.alert_cpu_temp) <= 0 && limits.cpu_temp) {
        $("#alertCpuTemp").value = limits.cpu_temp;
        $("#alertCpuTemp").title = "默认跟随当前 CPU 硬件设计上限";
      }
      if ($("#alertGpuTemp") && Number(cfg.settings.alert_gpu_temp) <= 0 && limits.gpu_temp) {
        $("#alertGpuTemp").value = limits.gpu_temp;
        $("#alertGpuTemp").title = "默认跟随当前 GPU 硬件设计上限";
      }
    }
    editorValues = r.editor_values || editorValues;
    if ((r.wallpaper || "") !== wallpaperActive || (r.wallpaper_error || "") !== wallpaperError) {
      wallpaperActive = r.wallpaper || ""; wallpaperError = r.wallpaper_error || ""; renderWallpaperSection();
    }
    videoErrors = r.video_errors || {};
    const c = $("#conn");
    c.className = "pill " + (r.status.connected ? "ok" : "bad");
    c.textContent = wallpaperActive ? `动态壁纸 · ${wallpaperActive}` : r.status.connected ? `已连接 · ${r.status.fps} 帧/秒` : r.status.message;
    c.title = r.status.connected ? (r.status.screen_id || "") : r.status.message;
    if (liveIndex !== r.current) { liveIndex = r.current; renderScreens(); }
    const pinned = r.pinned != null;
    $("#pinScreen").dataset.pinned = pinned ? "1" : "0";
    const sourceSignature = JSON.stringify([r.values.afterburner, r.values.rtss, r.values.presentmon, r.values.fps,
      r.values.fps_app, r.values.fps_source, r.admin_pending, r.admin_task, r.admin_error]);
    if (sourceSignature !== lastSourcesSignature) { lastSourcesSignature = sourceSignature; renderSources(r.values, r); }
    renderLayers();
    updateLiveReadouts();
    if ($("#tab-settings").classList.contains("active")) renderCatalog();
    $("#bootScreen").checked = !!r.boot_task;
    $("#pinScreen").textContent = pinned ? `恢复轮播 · ${cfg.screens[r.pinned]?.name || r.pinned}` : "立即显示";
  } catch {
    values = {};
    updateLiveReadouts();
    $("#conn").className = "pill bad"; $("#conn").textContent = "应用已关闭";
  }
}

function renderAll() {
  populateNeteaseTargets();
  $("#screenTitle").textContent = screen() ? `${screen().name} · ${logicalSize().join("×")}` : "";
  fitStage(); renderOverlay(); renderLayers(); renderProps(); refreshPreview();
  syncHistoryButtons();
}

async function init() {
  const st = await api("/api/state");
  ({ config: cfg, catalog, fonts, media, values } = st);
  editorValues = st.editor_values || {};
  lastSaved = JSON.stringify(cfg);
  if (st.version) $("#appVersion").textContent = `TURZX 屏境 ${st.version}`;
  liveIndex = st.current;
  // 默认选中正在副屏播放的屏幕，普通预览可直接复用实时帧，避免额外重绘。
  sel = Math.max(0, Math.min(liveIndex, cfg.screens.length - 1));
  $("#ffmpegWarn").hidden = st.ffmpeg;
  Object.entries(TYPES).forEach(([k, t]) => $("#addWidget").append(el("button", { onclick: () => addWidget(k) }, t.label)));
  bindSettings(); renderSkins(); renderMedia(); renderScreens(); renderAll(); initLayouts();
  window.addEventListener("resize", fitStage);
  setInterval(refreshPreview, 33);
  setInterval(pollStatus, 1000);
  pollStatus();
}
init();
