"""用户研究方法标识；保持无重型依赖，便于算法目录与服务共同引用。"""
JITLINE_METHOD = "jitline-user-train-v1"
DEEPJIT_METHOD = "deepjit-message-user-train-v1"
SEMANTIC_LR_METHOD = "codebert-semantic-lr-user-train-v1"
SEMANTIC_MLP_METHOD = "codebert-semantic-mlp-user-train-v1"
JITLINE_PACKAGE = "jitline-user-v1"
DEEPJIT_PACKAGE = "deepjit-message-user-v1"
SEMANTIC_PACKAGE = "codebert-semantic-user-v1"
SEMANTIC_PR_SCHEMA = "codebert-semantic-pr-v1"
SEMANTIC_OFFLINE_SCHEMA = "kamei14-semantic-codebert-v1"
SEMANTIC_ENCODER_ID = "microsoft/codebert-base"
SEMANTIC_ENCODER_REVISION = "3b0952feddeffad0063f274080e3c23d75e7eb39"
SEMANTIC_TRUNCATION_RULE = "diff-bound-v1"
SEMANTIC_METHODS = (SEMANTIC_LR_METHOD, SEMANTIC_MLP_METHOD)
USER_PACKAGE_FORMATS = (JITLINE_PACKAGE, DEEPJIT_PACKAGE, SEMANTIC_PACKAGE)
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
    SEMANTIC_LR_METHOD: {
        "label": "语义 + 专家 · 逻辑回归",
        "name": "CodeBERT 语义 + 专家特征（逻辑回归）", "category": "research",
        "detail": ("本地固定 CodeBERT mean-pooling 768 维 + 14 项 Git v2 特征；"
                   "逻辑回归 C=1/lbfgs/max_iter=1000/seed=2026；三方案并列"),
        "params": {}, "requires": ("sklearn", "torch", "transformers", "scipy"),
        "preprocess": ("scale",),
        "explanation": {"kind": "expert-occlusion-semantic-block",
                        "semanticBlock": "mean-replacement-v1",
                        "expert": "occlusion-mean-v1", "tokenLevel": False},
    },
    SEMANTIC_MLP_METHOD: {
        "label": "语义 + 专家 · MLP",
        "name": "CodeBERT 语义 + 专家特征（MLP）", "category": "research",
        "detail": ("本地固定 CodeBERT mean-pooling 768 维 + 14 项 Git v2 特征；"
                   "MLP hidden=(64,32)/alpha=1e-4/max_iter=200/seed=2026；三方案并列"),
        "params": {}, "requires": ("sklearn", "torch", "transformers", "scipy"),
        "preprocess": ("scale",),
        "explanation": {"kind": "expert-occlusion-semantic-block",
                        "semanticBlock": "mean-replacement-v1",
                        "expert": "occlusion-mean-v1", "tokenLevel": False},
    },
}
def is_research_method(name):
    return name in RESEARCH_METHODS


def is_semantic_method(name):
    return name in SEMANTIC_METHODS


def semantic_classifier(name):
    if name == SEMANTIC_LR_METHOD:
        return "logistic-regression"
    if name == SEMANTIC_MLP_METHOD:
        return "mlp"
    return None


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
    SEMANTIC_LR_METHOD: {
        "summary": "用固定 CodeBERT 的代码语义与 14 项提交特征训练线性分类器。",
        "strengths": ["消费新增代码文本", "训练快且可复现", "三方案并列便于核对"],
        "tradeoffs": ["需要本机已校验的 CodeBERT 权重", "CPU 编码耗时随样本增加"],
        "whenToUse": "已有含文本旁车的 Git v2 数据，需要语义与专家特征的可比基线时。",
        "visual": {"kind": "semantic-fusion", "input": "有界 diff 文本 + 14 项特征",
                   "output": "提交分 / 三方案指标",
                   "stages": ["文本截断", "CodeBERT 编码", "专家字段变换", "逻辑回归", "三方案评价"]},
    },
    SEMANTIC_MLP_METHOD: {
        "summary": "用固定 CodeBERT 的代码语义与 14 项提交特征训练两层 MLP。",
        "strengths": ["可学习语义与专家字段的非线性组合", "三方案并列便于核对"],
        "tradeoffs": ["需要本机已校验的 CodeBERT 权重", "CPU 编码与训练耗时更长"],
        "whenToUse": "语义融合已有线性基线，需要非线性对照时。",
        "visual": {"kind": "semantic-fusion", "input": "有界 diff 文本 + 14 项特征",
                   "output": "提交分 / 三方案指标",
                   "stages": ["文本截断", "CodeBERT 编码", "专家字段变换", "MLP", "三方案评价"]},
    },
}
