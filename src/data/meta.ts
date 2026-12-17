// 分类映射：数据层存英文 key，展示层映射为中文

export const DEVELOPER_TYPE_LABEL: Record<string, string> = {
  platform: '模型/平台大厂',
  consumer: '消费电子/硬件厂商',
  venture: 'AI 明星创业公司',
  indie: '独立新锐/众筹起家',
};

// 产品类型：按市场主流品类划分（不强制统一维度，数量多的单独立类）
export const PRODUCT_TYPE_LABEL: Record<string, string> = {
  glasses: 'AI 眼镜',
  earbuds: 'AI 耳机',
  recorder: 'AI 录音',
  translator: 'AI 翻译',
  ring: '智能戒指',
  pendant: 'AI 挂件/随身助手',
  robot: 'AI 机器人',
  toy: 'AI 玩具/教育',
  wearable: '智能手表/手环',
  other: '其他',
};

// 顶部导航 tab 用的简短标签
export const PRODUCT_TYPE_SHORT: Record<string, string> = {
  glasses: 'AI 眼镜',
  earbuds: 'AI 耳机',
  recorder: 'AI 录音',
  translator: 'AI 翻译',
  ring: '智能戒指',
  pendant: 'AI 挂件',
  robot: 'AI 机器人',
  toy: 'AI 玩具',
  wearable: '手表手环',
  other: '其他',
};

export const TYPE_EMOJI: Record<string, string> = {
  glasses: '👓',
  earbuds: '🎧',
  recorder: '🎙️',
  translator: '🌐',
  ring: '💍',
  pendant: '📿',
  robot: '🤖',
  toy: '🧸',
  wearable: '⌚',
  other: '📦',
};

export const DEVELOPER_TYPES = Object.keys(DEVELOPER_TYPE_LABEL);
export const PRODUCT_TYPES = Object.keys(PRODUCT_TYPE_LABEL);
