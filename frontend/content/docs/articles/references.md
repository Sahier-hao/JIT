本页列出本项目在提交级预测、标签构建、语义模型和评价口径上参考的论文，以及每篇论文在系统里的实际位置。论文被列出不等于对应模型已登记或可选；是否出现在模型选择器，仍以模型身份、兼容性和发布资格为准。原文链接在 2026-12-11 核对。

## 三种参考关系 {#reference-roles}

| 关系 | 含义 | 在本项目中的例子 |
| --- | --- | --- |
| 直接进入当前链路 | 特征、标签规则或评价口径用于当前分析、训练或评估 | Kamei 14 维特征、SZZ 标签、Popt 与 Recall@20%LOC |
| 离线复现 | 作者代码、权重或数据被真实运行，用于研究方法核对；离线复现本身不登记为产品模型，管理员另行预装的试用/发布包按语义模型管理 | DeepJIT、JITLine、JIT-Fine、JIT-Smart |
| 背景与延伸 | 提供方法思想或后续阅读，不声称已复现 | Hassan 熵特征、SZZ Unleashed、DeepLineDP |

同一个方法可能同时属于多类。下面每篇都写明实际用途和不能据此推出的结论。

## 提交级 JIT 方法 {#commit-level-methods}

### Kamei et al. (2013) {#kamei-2013}

**A Large-Scale Empirical Study of Just-in-Time Quality Assurance.** Yasutaka Kamei, Emad Shihab, Bram Adams, Ahmed E. Hassan, Audris Mockus, Anand Sinha, Naoyasu Ubayashi. *IEEE Transactions on Software Engineering* 39(6):757–773, 2013. [DOI 10.1109/TSE.2012.70](https://doi.org/10.1109/TSE.2012.70)

- **本项目参考**：14 项提交级变更度量作为 `kamei14-git-v2` 的特征口径；作者 12 字段发布表用于离线复现；成本感知评价用于审查预算。
- **当前边界**：本项目按提交聚合特征，原论文的样本单位是文件；统一 14 字段本地运行不是论文原配置；发布表没有作者身份历史，不能从该表重算 v3 的衰减 `rexp`。

### DeepJIT (2019) {#deepjit}

**DeepJIT: An End-to-End Deep Learning Framework for Just-in-Time Defect Prediction.** Thong Hoang, Hoa Khanh Dam, Yasutaka Kamei, David Lo, Naoyasu Ubayashi. *Proceedings of MSR 2019*, pp. 34–45. [DOI 10.1109/MSR.2019.00016](https://doi.org/10.1109/MSR.2019.00016)

- **本项目参考**：提交消息与变更代码的端到端表示；作者 OpenStack 权重、测试快照和作者入口用于离线推理与迁移对照。
- **当前边界**：作者快照的代码列是占位串，作者权重实际只消费提交消息；25 epoch 训练轮次不能消除这一限制，运行仍不构成代码级作者协议复现；本地迁移版使用本项目数据，不是作者协议。离线复现不自动登记为产品模型；管理员部署并开放消息版试用包后，可在 PR 审查的「语义模型（试用）」中选择。

### JITLine (2021) {#jitline}

**JITLine: A Simpler, Better, Faster, Finer-grained Just-In-Time Defect Prediction.** Chanathip Pornprasit, Chakkrit Tantithamthavorn. *Proceedings of MSR 2021*, pp. 369–379. [DOI 10.1109/MSR52588.2021.00049](https://doi.org/10.1109/MSR52588.2021.00049) · [arXiv 2103.07068](https://arxiv.org/abs/2103.07068)

- **本项目参考**：行级词袋与 14 项变更度量、随机森林和 LIME 行排序；作者代码、发布表和行级输出用于离线复现。
- **当前边界**：原 train/test pickle 未随 Zenodo 记录提供，现有两个数据版本是命名重建；作者表的 `idx` 是表内索引，不是 Git 行号。离线复现不自动登记为产品模型；管理员部署并开放 Java/多语言试用包后，可在 PR 审查的「语义模型（试用）」中选择行级排序与 LIME 词元贡献。

### JIT-Fine (2022) {#jit-fine}

**The Best of Both Worlds: Integrating Semantic Features with Expert Features for Defect Prediction and Localization.** Chao Ni, Wei Wang, Kaiwen Yang, Xin Xia, Kui Liu, David Lo. *Proceedings of ESEC/FSE 2022*, pp. 672–683. [DOI 10.1145/3540250.3549165](https://doi.org/10.1145/3540250.3549165)

- **本项目参考**：CodeBERT 语义特征与专家特征融合、注意力行定位；作者代码和 JIT-Defect4J 基准用于离线复现与 14 维基准。
- **当前边界**：本机只有 CPU，1 epoch 小跑，作者 50 epoch、序列 512、batch 24 协议未完成；JIT-Fine 行表没有文件列，Git 行号需另行按文本唯一匹配。离线复现不自动登记为产品模型；管理员部署并开放 Java/跨语言试用包后，可在「语义模型（试用）」中选择注意力与覆盖。

### JIT-Smart (2024) {#jit-smart}

**JIT-Smart: A Multi-task Learning Framework for Just-in-Time Defect Prediction and Localization.** Xiangping Chen, Furen Xu, Yuan Huang, Neng Zhang, Zibin Zheng. *Proceedings of the ACM on Software Engineering* 1(FSE), Article 1, 2024. [DOI 10.1145/3643727](https://doi.org/10.1145/3643727)

- **本项目参考**：共享 CodeBERT 提交分支、HAN 行分支和提交/行联合目标；作者代码和行标签用于离线复现与同批行级比较。
- **当前边界**：CPU 项目内和跨项目小跑，作者 50 epoch 联合训练与完整跨项目矩阵未完成；行输出可能包含删除侧，比较时只保留能映射到新侧的行。离线复现不自动登记为产品模型；管理员部署并开放 Java/跨语言试用包后，可在「语义模型（试用）」中选择行分与覆盖。

## 数据与标签 {#data-and-labels}

### SZZ (2005) {#szz}

**When Do Changes Induce Fixes?** Jacek Śliwerski, Thomas Zimmermann, Andreas Zeller. *Proceedings of MSR 2005*; ACM SIGSOFT Software Engineering Notes 30(4):1–5. [DOI 10.1145/1083142.1083147](https://doi.org/10.1145/1083142.1083147)

- **本项目参考**：用后续修复提交和 `git blame` 回溯引入提交的行级标签思路；`szz-full-v1` 优先 issue/PR 关联，关键词兜底，并保存修复提交、引入提交、路径和行号区间。
- **当前边界**：这是本项目实现，不是论文算法的逐项复现；重命名、跨文件传播和部分改写仍可能漏标；缺少 token 或离线时退化为关键词识别并记录。

### Shepperd et al. (2013) {#shepperd-2013}

**Data Quality: Some Comments on the NASA Software Defect Datasets.** Martin J. Shepperd, Qinbao Song, Zhongbin Sun, Carolyn Mair. *IEEE Transactions on Software Engineering* 39(9):1208–1215, 2013. [DOI 10.1109/TSE.2013.11](https://doi.org/10.1109/TSE.2013.11)

- **本项目参考**：数据质量报告的完整性、一致性与数值校验口径；报告把逐字段缺失、重复提交、标签冲突、时间越界和数值违规分别计数，并保留示例提交与阈值。
- **当前边界**：本项目没有复现论文对 NASA 数据集的比较，也不据此给出数据集“可用/不可用”的结论；报告只列事实与风险状态，不推断真实错标率。

### Herbold et al. (2022) {#herbold-2022}

**Problems with SZZ and features: An empirical study of the state of practice of defect prediction data collection.** Steffen Herbold, Alexander Trautsch, Fabian Trautsch, Benjamin Ledel. *Empirical Software Engineering* 27(2):42, 2022. [DOI 10.1007/s10664-021-10092-4](https://doi.org/10.1007/s10664-021-10092-4)

**A fine-grained data set and analysis of tangling in bug fixing commits.** Steffen Herbold, Alexander Trautsch, Benjamin Ledel. *Empirical Software Engineering* 27(6):125, 2022. [DOI 10.1007/s10664-021-10083-5](https://doi.org/10.1007/s10664-021-10083-5)

- **本项目参考**：数据质量报告把修复识别来源（issue 关联与仅关键词）、单修复回溯出多个引入提交、超大引入提交（`la+ld` 的 P99 或固定阈值）列为标签可信度风险；这些信号来自已保存的 SZZ 证据与采集统计。
- **当前边界**：本项目没有复现论文的人工验证或纠缠分类器；风险比例不等于真实错标率，也不改写现有二元标签、模型输入或历史结果。

### Catolino et al. (2019) {#catolino-2019}

**Not all bugs are the same: Understanding, characterizing, and classifying bug types.** Gemma Catolino, Fabio Palomba, Damian A. Tamburri, Alexander Serebrenik. *Journal of Systems and Software* 152:165–181, 2019. [DOI 10.1016/j.jss.2019.03.002](https://doi.org/10.1016/j.jss.2019.03.002)

- **本项目参考**：采用论文的 9 类缺陷类型（配置、数据库、GUI、网络、性能、权限/弃用、程序异常、安全、测试代码），另加「未分类」，作为 SZZ 修复提交的类型体系；分类默认规则版本为 `defect-type-rules-v1`，`defect-type-rules-v2` 需显式选择；旧数据保留 `defect-type-rules-v1` 记录。
- **当前边界**：本项目只实现可解释的关键词规则，按 issue labels > issue 标题 > 提交说明的顺序取信号，并标注高/中/低/无置信档；不是论文分类器的复现，也没有人工标注后的准确率。类型不改变二元缺陷标签，不进入模型入模特征。

### McIntosh & Kamei (2018) {#mcintosh-kamei-2018}

**Are Fix-Inducing Changes a Moving Target? A Longitudinal Case Study of Just-in-Time Defect Prediction.** Shane McIntosh, Yasutaka Kamei. *IEEE Transactions on Software Engineering* 44(5):412–428, 2018. [DOI 10.1109/TSE.2017.2693980](https://doi.org/10.1109/TSE.2017.2693980)

- **本项目参考**：发布者复现包提供 OpenStack 六字段基线数据；论文的纵向观察用于理解同一条提交的风险会随时间研究窗口变化。
- **当前边界**：六字段不是完整 Kamei14；`kamei14-git-v3` 的 `rexp = Σ 1/(1+age/365.25)` 是本项目自定义研究 schema，不是该论文或 Kamei 2013 的原配置复现，也未通过发布资格。

## 语义模型与特征 {#semantic-and-features}

### CodeBERT (2020) {#codebert}

**CodeBERT: A Pre-Trained Model for Programming and Natural Languages.** Zhangyin Feng, Daya Guo, Duyu Tang, Nan Duan, Xiaocheng Feng, Ming Gong, Linjun Shou, Bing Qin, Ting Liu, Daxin Jiang, Ming Zhou. *Findings of EMNLP 2020*, pp. 1536–1547. [DOI 10.18653/v1/2020.findings-emnlp.139](https://doi.org/10.18653/v1/2020.findings-emnlp.139) · [arXiv 2002.08155](https://arxiv.org/abs/2002.08155)

- **本项目参考**：固定 revision 的 `microsoft/codebert-base` 作为 JIT-Fine、JIT-Smart 和用户语义融合方法的代码编码器；编码只读本机已校验权重，不下载或替换。
- **当前边界**：只使用冻结权重和固定哈希，不声称微调或复现论文下游性能。语义融合方法可在含文本旁车与成熟标签的 Git v2 数据上训练，训练时并列仅专家、仅语义和语义 + 专家三方案；登记后用于 PR 与含文本分支分析，缺少代码文本的提交显示未评分，不写零分或回退纯专家分。

### Hassan (2009) {#hassan-2009}

**Predicting Faults Using the Complexity of Code Changes.** Ahmed E. Hassan. *Proceedings of ICSE 2009*, pp. 78–88. [DOI 10.1109/ICSE.2009.5070510](https://doi.org/10.1109/ICSE.2009.5070510)

- **本项目参考**：变更文件分布的熵作为 Kamei 14 维中的 `entropy` 特征来源。
- **当前边界**：该特征经 Kamei 14 维 schema 继承使用，本项目没有单独重跑论文的复杂度模型；不能把单个熵值解释为缺陷原因。

## 评价口径 {#evaluation-metrics}

### Mende & Koschke (2010) {#mende-koschke-2010}

**Effort-Aware Defect Prediction Models.** Thilo Mende, Rainer Koschke. *Proceedings of CSMR 2010*, pp. 107–116. [DOI 10.1109/CSMR.2010.18](https://doi.org/10.1109/CSMR.2010.18)

- **本项目参考**：成本感知评价思想，用于模型卡和发布资格中的 Popt、Recall@20%LOC 等审查预算指标。
- **当前边界**：本项目的 Popt 是「整提交成本、密度排序、oracle/worst 归一化」的冻结实现，零成本、无正例或分母退化时返回空值和原因；不声称与论文公式逐项一致，也不能跨指标集直接比较。

### Platt (1999) {#platt-1999}

**Probabilistic Outputs for Support Vector Machines and Comparisons to Regularized Likelihood Methods.** John C. Platt. In *Advances in Large Margin Classifiers*, MIT Press, 1999, pp. 61–74. [PDF](https://www.cs.colorado.edu/~mozer/Teaching/syllabi/6622/papers/Platt1999.pdf)

- **本项目参考**：用 sigmoid 校准器把模型分数映射为概率；本项目固定为 `sigmoid(a · logit(p) + b)`，只在父模型冻结验证分区拟合，要求斜率保持严格单调。
- **当前边界**：本项目没有实现原始论文的平滑目标与完整优化过程，也不把校准后概率当作真实缺陷率。

### Niculescu-Mizil & Caruana (2005) {#isotonic-calibration}

**Predicting Good Probabilities with Supervised Learning.** Alexandru Niculescu-Mizil, Rich Caruana. *Proceedings of ICML 2005*, pp. 625–632. [DOI 10.1145/1102351.1102430](https://doi.org/10.1145/1102351.1102430)

- **本项目参考**：isotonic 保序回归校准；本项目保存阈值点并按固定规则与 Platt 并列比较验证集 Brier 与 log loss。
- **当前边界**：isotonic 可能产生并列并改变排序指标；报告如实给出并列数量与 AP、Popt 的前后数值，不声称校准一定改善排序。

### Brier (1950) {#brier-1950}

**Verification of Forecasts Expressed in Terms of Probability.** Glenn W. Brier. *Monthly Weather Review* 78(1):1–3, 1950. [DOI 10.1175/1520-0493(1950)078<0001:VOFEIT>2.0.CO;2](https://doi.org/10.1175/1520-0493(1950)078%3C0001:VOFEIT%3E2.0.CO;2)

- **本项目参考**：Brier 分数作为验证集选型主指标和测试集前后对照指标。
- **当前边界**：Brier 只衡量概率与二元标签的平方差，不修复 SZZ 标签噪声，也不单独证明校准模型优于父模型。

## 延伸阅读 {#further-reading}

以下论文提供方法背景，但本项目没有直接调用或复现，列出来便于继续阅读。

### SZZ Unleashed (2019) {#szz-unleashed}

**SZZ Unleashed: An Open Implementation of the SZZ Algorithm — Featuring Example Usage in a Study of Just-in-Time Bug Prediction for the Jenkins Project.** Markus Borg, Oscar Svensson, Kristian Berg, Daniel Hansson. *Proceedings of MaLTeSQuE 2019*, pp. 7–12. [DOI 10.1145/3340482.3342742](https://doi.org/10.1145/3340482.3342742) · [arXiv 1903.01742](https://arxiv.org/abs/1903.01742)

- **阅读价值**：提供 SZZ 的开源实现和行号映射实践，便于比较不同标签实现的差异。
- **当前边界**：本项目没有直接调用该实现；列在这里用于理解 SZZ 的工程取舍，不表示标签结果与它一致。

### DeepLineDP (2023) {#deeplinedp}

**DeepLineDP: Towards a Deep Learning Approach for Line-Level Defect Prediction.** Chanathip Pornprasit, Chakkrit Kla Tantithamthavorn. *IEEE Transactions on Software Engineering* 49(1):84–98, 2023. [DOI 10.1109/TSE.2022.3144348](https://doi.org/10.1109/TSE.2022.3144348)

- **阅读价值**：文件级与行级缺陷预测的深度学习方法，可作为行级研究的外部对照。
- **当前边界**：本项目当前行级语义模型不是 DeepLineDP；未做该论文的复现或比较，不能把现有行级排序称为 DeepLineDP 结果。

## 论文、复现与产品模型不是一回事 {#where-to-verify}

- 论文列出只说明思想来源，不说明本项目已复现或已登记模型。
- 作者复现状态、数据版本和当前阻塞见[多语言能力与证据](#/docs/multilanguage-capabilities?section=method-capabilities)；七语言固定输入和指标见[七语言当前证据](#/docs/multilanguage-capabilities?section=language-evidence)。
- 标签状态和观察期见[缺陷标签与评估指标](#/docs/labels-and-metrics?section=label-states)；数据质量检查、阈值与清洗路径见[数据质量评价](#/docs/data-quality?section=overview)和[数据清洗与派生版本](#/docs/data-cleaning)。
- 语义模型分组、兼容性、概率校准与模型选择规则见[模型库、语义模型与概率校准](#/docs/model-library-and-calibration?section=groups)和[从数据到训练、预测与评估](#/docs/data-training-evaluation?section=models)。
- 产品中可选模型只来自已登记、已启用、兼容且 ready 的模型；语义模型试用/发布包还要由管理员显式部署和开放，论文中的方法不会自动进入选择器。
