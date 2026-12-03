"""用户研究方法标识；保持无重型依赖，便于算法目录与服务共同引用。"""
JITLINE_METHOD = "jitline-user-train-v1"
DEEPJIT_METHOD = "deepjit-message-user-train-v1"
JITLINE_PACKAGE = "jitline-user-v1"
DEEPJIT_PACKAGE = "deepjit-message-user-v1"
USER_PACKAGE_FORMATS = (JITLINE_PACKAGE, DEEPJIT_PACKAGE)
RESEARCH_METHODS = {
    JITLINE_METHOD: {
        "label": "JITLine", "name": "JITLine · 我的训练", "category": "research",
        "detail": "CountVectorizer + SMOTE + 随机森林；只用真实新增代码、14 项 Git v2 特征和成熟标签",
        "params": {}, "requires": ("sklearn", "imblearn", "lime", "scipy"),
        "preprocess": (),
        "explanation": {"kind": "lime-token-contribution", "seed": 42, "samples": 512,
                        "backgroundRows": 256, "aggregation": "sum-positive-token-weights",
                        "discretizeContinuous": False, "randomStateScope": "commit"},
    },
    DEEPJIT_METHOD: {
        "label": "DeepJIT 消息版", "name": "DeepJIT · 我的训练消息版", "category": "research",
        "detail": "提交说明 + 固定作者代码占位输入；真实提交标签，CPU 训练",
        "params": {}, "requires": ("torch",), "preprocess": (),
        "explanation": {"kind": "commit-message", "maxMessageTokens": 256,
                        "codeInput": "constant-author-placeholder"},
    },
}
def is_research_method(name):
    return name in RESEARCH_METHODS


GUIDES = {    JITLINE_METHOD: {
        "summary": "用真实新增代码的词袋、14 项提交特征和成熟标签训练行排序模型。",
        "strengths": ["消费真实 diff 代码", "行级输出带 LIME 词元贡献"],
        "tradeoffs": ["需要带文本旁车的数据版本", "代码词表只覆盖训练中出现过的词元"],
        "whenToUse": "已有含提交说明和新增代码的仓库数据，需要提交分与行级排序时。",
        "visual": {"kind": "jitline", "input": "新增代码 + 14 项特征", "output": "提交分 / 行分",
                   "stages": ["代码词袋", "SMOTE", "随机森林", "LIME 行贡献"]},
    },
    DEEPJIT_METHOD: {
        "summary": "用提交说明训练 DeepJIT 消息分支，输出提交分。",
        "strengths": ["训练与推理轻量", "只消费真实提交说明"],
        "tradeoffs": ["不读取代码文本", "不提供行级输出"],
        "whenToUse": "已有提交说明与成熟标签，需要消息版提交分时。",
        "visual": {"kind": "deepjit", "input": "提交说明", "output": "提交分",
                   "stages": ["消息词表", "CNN 编码", "固定代码占位分支", "sigmoid 输出"]},
    },
}
