# 06｜机器视觉课程知识点清单与案例关联矩阵 v1

**15 个案例 · 8 个主题 · 41 个知识点 · 72 条关联**。范围是[随仓库交付的课程 v1](../backend/mvstudy/domains/cases/course_pack.py#L17)，案例版本均为 1。主题是助教的检索分组，不改课程原分类。本文是第一版人工标注设计，不代表在线课程的最新发布状态。

- 想知道**某案例教什么**，看[案例索引](#案例索引)；想找**某知识点去哪里学**，看[反向矩阵](#反向矩阵)。
- [知识点词典](#知识点词典)界定每个概念。[关联依据](#关联依据)逐条列出角色、差异和原文位置。[典型提问](#典型提问)演示如何选课或追问。

## 读表规则

| 标记 | 含义 | 推荐时怎么用 |
| --- | --- | --- |
| 核 · 40 条 | 核心讲授：材料解释机制、判断规则或组织专门练习 | 问“哪里能学”时优先；不等价于有独立实验按钮 |
| 用 · 21 条 | 实际使用：例程或实验流程中用到，但不展开教学 | 问“在哪里用到”时返回，说明在流程中的作用 |
| 前 · 3 条 | 建议先了解：根据两案内容给出的学习建议 | 读作“理解本案前可先学此点”；不是课程门槛，也不能反向当作授课证据 |
| 辨 · 8 条 | 辨析：讲义明确对照，或编辑并读两份材料后提出对照 | 只在比较、澄清误解时用，不能算作已教授或实现 |
| — | 本版不建立该类关系 | 不从标题、同名参数或相似输出补推关系 |

关系以 **案例编号、案例版本、知识点 ID** 唯一确定。每对只记一个主要角色，优先写实质教学或使用；具体差异写在关联说明里。K 编号是本稿短码，英文 ID 是稳定标识。别名可帮助定位；学生问法、参数名、函数名只提供线索，不作为无条件同义词。

## 案例索引

每行对应一个案例。点击课程名可查讲义，按 K 编号可在反向矩阵中查相关案例。例如，12 用 K34（Canny）提取边缘，讲授这一步的是 11。

| 案例 · 课程名 | 级别 | 核 | 用 | 前 | 辨 |
| --- | --- | --- | --- | --- | --- |
| [01 高斯滤波与二值化](../backend/mvstudy/domains/cases/course_v1/preprocess/lesson.md) | 入门 | K04、K05 | K09、K10 | — | K17 |
| [02 棋盘格内角点检测](../backend/mvstudy/domains/cases/course_v1/camera-calib/lesson.md) | 入门 | K03 | K01 | — | — |
| [03 居中标注与像素坐标](../backend/mvstudy/domains/cases/course_v1/image-annotate/lesson.md) | 入门 | K01、K02 | — | — | — |
| [04 灰度阈值分割](../backend/mvstudy/domains/cases/course_v1/binary-segment/lesson.md) | 入门 | K09、K10 | — | — | — |
| [05 OCR 前处理：字符候选区](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md) | 进阶 | K19、K20、K21、K22 | K02、K09、K10、K11 | K06 | K24 |
| [06 Sobel 方向梯度](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md) | 入门 | K25、K26、K27、K28、K29 | — | — | — |
| [07 ORB 特征点检测](../backend/mvstudy/domains/cases/course_v1/orb/lesson.md) | 进阶 | K35、K36 | K37 | — | — |
| [08 形态学开闭运算](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md) | 入门 | K14、K15、K16、K17、K18 | K09、K10 | — | K04 |
| [09 水平差分与双阈值](../backend/mvstudy/domains/cases/course_v1/edge/lesson.md) | 入门 | K30、K31 | K26 | — | K33、K34 |
| [10 直方图均衡化](../backend/mvstudy/domains/cases/course_v1/equalize/lesson.md) | 入门 | K06、K07、K08 | — | — | — |
| [11 Canny 边缘检测](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md) | 进阶 | K31、K33、K34 | K25、K29、K32 | K27 | K30 |
| [12 概率霍夫线段检测](../backend/mvstudy/domains/cases/course_v1/hough-lines/lesson.md) | 进阶 | K40、K41 | K01、K34 | — | — |
| [13 Harris 角点响应](../backend/mvstudy/domains/cases/course_v1/harris/lesson.md) | 进阶 | K35、K38、K39 | K16、K25 | K26 | — |
| [14 HSV 颜色分割](../backend/mvstudy/domains/cases/course_v1/hsv-segment/lesson.md) | 入门 | K12、K13 | K10 | — | K09 |
| [15 外轮廓与面积筛选](../backend/mvstudy/domains/cases/course_v1/contours/lesson.md) | 进阶 | K23、K24 | K09、K10 | — | K21 |

## 反向矩阵

每行对应一个知识点，按角色列出相关案例序号。未列出的案例与该知识点没有标注关系。**38 个知识点有核心讲授；K11、K32、K37 仅在流程中使用。** 问到大津法推导、非极大值抑制的独立实验或描述子匹配时，可指出相应片段，不把它们说成已有专题课。

| 编号 | 知识点 | 核 · 去哪学 | 用 · 哪里用 | 前 · 哪些课建议先懂 | 辨 · 哪些课做对照 |
| --- | --- | --- | --- | --- | --- |
| K01 | 图像像素坐标 | 03 | 02、12 | — | — |
| K02 | 矩形框几何 | 03 | 05 | — | — |
| K03 | 棋盘格内角点 | 02 | — | — | — |
| K04 | 高斯滤波 | 01 | — | — | 08 |
| K05 | 平滑尺度与细节保留 | 01 | — | — | — |
| K06 | 灰度直方图 | 10 | — | 05 | — |
| K07 | 全局直方图均衡化 | 10 | — | — | — |
| K08 | 逐像素加权混合 | 10 | — | — | — |
| K09 | 灰度阈值分割 | 04 | 01、05、08、15 | — | 14 |
| K10 | 二值掩膜与前景极性 | 04 | 01、05、08、14、15 | — | — |
| K11 | 大津法自动选阈 | — | 05 | — | — |
| K12 | HSV 颜色空间 | 14 | — | — | — |
| K13 | HSV 范围分割 | 14 | — | — | — |
| K14 | 形态学结构元素 | 08 | — | — | — |
| K15 | 形态学腐蚀 | 08 | — | — | — |
| K16 | 形态学膨胀 | 08 | 13 | — | — |
| K17 | 形态学开运算 | 08 | — | — | 01 |
| K18 | 形态学闭运算 | 08 | — | — | — |
| K19 | 前景像素连通性 | 05 | — | — | — |
| K20 | 连通域标记 | 05 | — | — | — |
| K21 | 连通域像素面积 | 05 | — | — | 15 |
| K22 | 字符候选区定位 | 05 | — | — | — |
| K23 | 外轮廓提取 | 15 | — | — | — |
| K24 | 轮廓几何面积 | 15 | — | — | 05 |
| K25 | 图像梯度 | 06 | 11、13 | — | — |
| K26 | 方向导数与边缘走向 | 06 | 09 | 13 | — |
| K27 | 梯度幅值 | 06 | — | 11 | — |
| K28 | Sobel 算子 | 06 | — | — | — |
| K29 | 梯度响应筛选 | 06 | 11 | — | — |
| K30 | 水平邻点绝对差 | 09 | — | — | 11 |
| K31 | 双阈值强弱分档 | 09、11 | — | — | — |
| K32 | 边缘非极大值抑制 | — | 11 | — | — |
| K33 | 滞后阈值与弱边追踪 | 11 | — | — | 09 |
| K34 | Canny 边缘检测 | 11 | 12 | — | 09 |
| K35 | 局部特征的可区分性 | 07、13 | — | — | — |
| K36 | ORB 关键点检测 | 07 | — | — | — |
| K37 | 局部特征描述子 | — | 07 | — | — |
| K38 | Harris 角点响应 | 13 | — | — | — |
| K39 | 相对响应阈值 | 13 | — | — | — |
| K40 | 霍夫参数空间投票 | 12 | — | — | — |
| K41 | 概率霍夫线段检测 | 12 | — | — | — |

## 知识点词典

划分标准是“学生能否单独问、能否给出不同的判断或观察”。例如灰度比较符不同仍是 K09；测量对象从前景像素变为轮廓多边形则拆为 K21、K24。下面的目标说明知识点范围，不表示每个关联案例都能完整教授它。

### 1. 坐标与标注

| 编号与稳定 ID | 标准名 | 别名或英文对照 | 理解目标 | 学生可能怎样问 |
| --- | --- | --- | --- | --- |
| K01 `image_pixel_coordinates` | 图像像素坐标 | 像素坐标系 / pixel coordinates | 能用左上角为原点、x 向右、y 向下的坐标表示位置。 | 补边后画回原图，坐标怎么变？ |
| K02 `bounding_box_geometry` | 矩形框几何 | 边界框几何 / bounding box geometry | 能在左上角、宽高和两端点之间换算，先确认端点是否包含。 | 为什么右下角要减一？ |
| K03 `chessboard_inner_corners` | 棋盘格内角点 | 棋盘内交点 / chessboard inner corners | 能从方格布局推出内交点列数与行数，判断网格是否正确。 | 棋盘尺寸该填格数还是交点数？ |

### 2. 灰度与增强

| 编号与稳定 ID | 标准名 | 别名或英文对照 | 理解目标 | 学生可能怎样问 |
| --- | --- | --- | --- | --- |
| K04 `gaussian_filtering` | 高斯滤波 | 高斯平滑 / Gaussian blur | 能解释按距离加权的邻域平均为何能减弱孤立噪点。 | 为什么白噪点会变暗？ |
| K05 `smoothing_kernel_scale` | 平滑尺度与细节保留 | 平滑核尺度 / smoothing kernel scale | 能在分割阈值不变时，比较窗口大小对噪点与细线的影响。 | 增大滤波核，为什么连线也断了？ |
| K06 `grayscale_histogram` | 灰度直方图 | 灰度频数分布 / grayscale histogram | 能区分灰度跨度、实际灰度级数与每级像素频数。 | 最大值减最小值是 255，灰度级就齐了吗？ |
| K07 `histogram_equalization` | 全局直方图均衡化 | 全局灰度均衡 / global histogram equalization | 能解释按累计像素比例重映射灰度的效果和信息恢复上限。 | 刻度怎么变清楚了，能找回丢失的细节吗？ |
| K08 `pixelwise_weighted_blending` | 逐像素加权混合 | 图像加权融合 / weighted blending | 能根据权重解释同位置两幅图各贡献多少。 | 均衡强度减半，是阈值减半吗？ |

### 3. 阈值与分割

| 编号与稳定 ID | 标准名 | 别名或英文对照 | 理解目标 | 学生可能怎样问 |
| --- | --- | --- | --- | --- |
| K09 `intensity_thresholding` | 灰度阈值分割 | 灰度阈值化 / intensity thresholding | 能给定灰度、比较符和阈值，判断像素属于哪一类。 | 灰度刚好等于阈值会变白吗？ |
| K10 `binary_mask` | 二值掩膜与前景极性 | 二值掩码 / binary mask | 能读出前景与背景，区分反选、移动分割界限和提取边界。 | 反选和调高阈值有什么不同？ |
| K11 `otsu_thresholding` | 大津法自动选阈 | 大津法 / Otsu thresholding | 能指出阈值来自灰度分布，区别于手工给定常数。 | 没填灰度阈值，字符是怎么分出来的？ |
| K12 `hsv_color_space` | HSV 颜色空间 | HSV 色彩空间 / HSV color space | 能区分色相、饱和度、明度，并说明编码范围的适用条件。 | 色相相同，鲜艳程度和明暗各看哪个通道？ |
| K13 `hsv_range_segmentation` | HSV 范围分割 | HSV 区间分割 / HSV range segmentation | 能按三个通道的闭区间联合判断像素是否入选。 | 浅绿的色相合格，为什么还是黑的？ |

### 4. 数学形态学

| 编号与稳定 ID | 标准名 | 别名或英文对照 | 理解目标 | 学生可能怎样问 |
| --- | --- | --- | --- | --- |
| K14 `structuring_element` | 形态学结构元素 | 形态学核 / structuring element | 能用邻域的形状和大小解释哪些前景结构能容下它。 | 为什么三乘三的方块会影响细线？ |
| K15 `morphological_erosion` | 形态学腐蚀 | 腐蚀 / erosion | 能判断白色前景中哪些位置放得下整个结构元素。 | 腐蚀后哪些白点会消失？ |
| K16 `morphological_dilation` | 形态学膨胀 | 膨胀 / dilation | 能解释局部较大值向邻域扩展，在二值图上表现为白区扩张。 | 为什么强响应旁边也出现了标记？ |
| K17 `morphological_opening` | 形态学开运算 | 开运算 / morphological opening | 能按先腐蚀后膨胀解释去小白点时细节可能丢失。 | 怎样清掉钥匙外的小白点？ |
| K18 `morphological_closing` | 形态学闭运算 | 闭运算 / morphological closing | 能按先膨胀后腐蚀解释窄黑缝为何可能被补上。 | 想把杆上的小断缝接起来，先做哪一步？ |

### 5. 区域与轮廓

| 编号与稳定 ID | 标准名 | 别名或英文对照 | 理解目标 | 学生可能怎样问 |
| --- | --- | --- | --- | --- |
| K19 `pixel_connectivity` | 前景像素连通性 | 像素邻接与连通 / pixel connectivity | 能在指定邻域下判断前景像素能否通过相邻像素连成一片。 | 只碰到对角的笔画算在一起吗？ |
| K20 `connected_component_labeling` | 连通域标记 | 连通分量标记 / connected component labeling | 能解释为什么同一块前景共享标签，以及如何排除背景。 | 统计结果为什么要跳过第零行？ |
| K21 `component_pixel_area` | 连通域像素面积 | 连通分量像素数 / component pixel count | 能按一个连通域内实际前景像素数筛选区域。 | 两个框一样大，笔画少的为什么先被滤掉？ |
| K22 `character_candidate_localization` | 字符候选区定位 | 字符候选框提取 / character candidate localization | 能判断哪些区域值得框出，并区分定位候选与识别字符。 | 画出四个框，是否已经读出了文字？ |
| K23 `external_contour_extraction` | 外轮廓提取 | 最外层轮廓检测 / external contour extraction | 能识别最外层边界，解释为何内孔不另计一个物体。 | 垫圈内圈为什么没被画出来？ |
| K24 `contour_geometric_area` | 轮廓几何面积 | 轮廓多边形面积 / contour area | 能按轮廓顶点围成的面积筛选，并判断孔洞对估算的影响。 | 外轮廓面积可以当作垫圈用料吗？ |

### 6. 梯度与边缘

| 编号与稳定 ID | 标准名 | 别名或英文对照 | 理解目标 | 学生可能怎样问 |
| --- | --- | --- | --- | --- |
| K25 `image_gradient` | 图像梯度 | 灰度梯度 / image gradient | 能用局部灰度变化解释梯度响应，区分变化剧烈与像素很亮。 | 白色窗框的内部为什么没有强响应？ |
| K26 `derivative_vs_edge_direction` | 方向导数与边缘走向 | 求导方向与边缘方向 / derivative vs edge orientation | 能区分沿哪个轴求变化与边缘沿哪个方向延伸。 | 为什么选 x 却看见竖边？ |
| K27 `image_gradient_magnitude` | 梯度幅值 | 梯度模长 / gradient magnitude | 能区分单向绝对值和合成幅值，解释为何不能把两张结果简单相加。 | 两个方向白像素数之和为什么不同于 both？ |
| K28 `sobel_operator` | Sobel 算子 | 索贝尔算子 / Sobel operator | 能用 Sobel 分别获得横纵导数并说明保留浮点响应的原因。 | 求导后为什么不立刻转为八位灰度？ |
| K29 `gradient_response_thresholding` | 梯度响应筛选 | 梯度阈值判定 / gradient thresholding | 能指出被比较的是梯度响应，而非原图亮度。 | 边缘检测的阈值能直接当灰度值吗？ |
| K30 `horizontal_difference` | 水平邻点绝对差 | 左右邻点差分 / absolute left–right difference | 能按左右邻点之差的绝对值预测本例响应和边界处理。 | 为什么有些竖边会有两列宽？ |
| K31 `dual_threshold_classification` | 双阈值强弱分档 | 双阈值分类 / dual threshold classification | 能用两个界限区分无、弱、强响应，区分初始类别与最终输出。 | 低阈值和高阈值之间的响应算哪一档？ |
| K32 `non_maximum_suppression` | 边缘非极大值抑制 | 沿梯度方向的非极大值抑制 / edge NMS | 能说明沿梯度方向保留局部峰值与边缘变细的关系。 | Canny 为什么能把宽边变细？ |
| K33 `hysteresis_thresholding` | 滞后阈值与弱边追踪 | 滞后阈值法 / hysteresis thresholding | 能依据是否连到强边判断弱响应的去留。 | 两条同样暗的边为什么只剩一条？ |
| K34 `canny_edge_detection` | Canny 边缘检测 | 坎尼边缘检测 / Canny edge detection | 能串联梯度、细化与强弱连接，解释最终黑白边缘图。 | Canny 和三档差分图哪里不同？ |

### 7. 局部特征

| 编号与稳定 ID | 标准名 | 别名或英文对照 | 理解目标 | 学生可能怎样问 |
| --- | --- | --- | --- | --- |
| K35 `local_feature_distinctiveness` | 局部特征的可区分性 | 局部辨识度 / local feature distinctiveness | 能对比平坦区、直边和转角附近的定位难度。 | 沿均匀直线移动，为什么很难定点？ |
| K36 `orb_keypoint_detection` | ORB 关键点检测 | ORB 特征点检测 / ORB keypoint detection | 能解释多尺度候选、按响应保留和数量上限之间的关系。 | 上限设为 300 为什么没有 300 个绿圈？ |
| K37 `feature_descriptor` | 局部特征描述子 | 局部描述符 / local feature descriptor | 能区分关键点的位置和伴随计算的局部描述信息。 | ORB 返回的点和描述子是同一件事吗？ |
| K38 `harris_corner_response` | Harris 角点响应 | 哈里斯角点响应 / Harris corner response | 能用多方向变化与对比度解释角点响应强弱及其空间分布。 | 形状一样的折角，为什么颜色暗的响应更弱？ |
| K39 `relative_response_thresholding` | 相对响应阈值 | 相对峰值阈值 / relative response thresholding | 能用全图最大正响应的比例解释筛选，不把百分数当像素值。 | quality 为 10 是只留前 10% 的点吗？ |

### 8. 直线与线段

| 编号与稳定 ID | 标准名 | 别名或英文对照 | 理解目标 | 学生可能怎样问 |
| --- | --- | --- | --- | --- |
| K40 `hough_voting` | 霍夫参数空间投票 | 霍夫投票 / Hough voting | 能解释共线的边缘点为何支持相近的法向距离和角度参数。 | 零散的边缘点怎样支持同一条直线？ |
| K41 `probabilistic_hough_lines` | 概率霍夫线段检测 | 概率霍夫线段提取 / probabilistic Hough lines | 能区分最短长度和最大间隔，判断保留、连接的是哪些线段。 | 调大最短长度，就能只留下车道线吗？ |

## 典型提问

未选案例时，应先分清用户要学原理、找应用还是比较结果。已经指明案例时，先按该版本解释，再指出别的案例为何不同。

| 用户问题 | 推荐或澄清 | 判定依据 |
| --- | --- | --- |
| 灰度等于 127 会不会变白？ | 04、15；如果先做平滑再看 01 | 按默认设置，原灰度 127 在 04 变白（≥），在 15 变黑（>）。01 对平滑后的灰度作判断，阈值为 128。 |
| min_area 调大后为什么少了一个？ | 先问：字符框还是垫圈外轮廓？ | 字符看 05 的 K21，垫圈看 15 的 K24。两案都保留达到下限的对象，但一个数前景像素，一个算几何面积。 |
| 双阈值会留下灰色的弱边吗？ | 先看 09，再对照 11 | 共享 K31。09 把灰色作为输出，11 还用 K33 检查连接，最后只输出黑白边缘。 |
| 我想学 Canny，怎么推荐？ | 首选 11；若问怎么拿它找线段，再看 12 | K34 在 11 是核心，在 12 是前处理，在 09 只用于对照。提到 Canny 不等于教 Canny。 |
| 只想去掉小白点，选哪一课？ | 先问输入是灰度图还是二值前景 | 灰度图看 01 的 K04；二值前景看 08 的 K17。两者都可能影响细线，不能只按“去噪”匹配。 |
| 角点怎么检测？ | 先问想找棋盘网格、解释响应，还是限制关键点数量 | 分别对应 02 的 K03、13 的 K38、07 的 K36。若想解释直边难定位，07 和 13 共同讲 K35。 |
| 膨胀会把两个物体连起来吗？ | 二值邻域看 08；若问橙色标记变大看 13 | 共享 K16。08 处理白色前景，13 处理响应图用于显示，不能推断角点数增加。 |
| 阈值该设多大？ | 先问筛的是什么，或请用户给出案例 | 灰度 K09、梯度 K29、强弱分档 K31、Harris 相对峰值 K39、颜色区间 K13 和面积下限 K21/K24 不共享数值。 |
| 想做 OCR、相机标定或车道识别 | 先说明缺哪一步，再提供相关前处理案例 | 05 只定位候选；02 只找棋盘观测点；12 只找几何线段。不能推荐为端到端识别或参数估计。 |

## 关联依据

以下逐条记录是两张索引的共同依据。**讲、例、练**分别指学生版讲义、Python 示例和练习，数字为行号；前缀案例号表示另一个案例。例如“15 讲5”指案例 15 讲义第 5 行。**课内对照**是讲义本身的比较，**跨案对照**及**先修建议**是编辑判断。链接供仓库内审阅，实际答疑仍应按用户可见性取证。

### 01 高斯滤波与二值化 · `cv-01-preprocess`

图像增强 · 入门 · [练习](../backend/mvstudy/domains/cases/course_v1/preprocess/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/preprocess/example.py)　**范围**：先平滑再分割，可能切断细线；不能只看原灰度。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K04 高斯滤波 | 高斯邻域加权能压低孤立亮点，成片亮区的中心受影响较小。 | [讲2](../backend/mvstudy/domains/cases/course_v1/preprocess/lesson.md#L2) |
| 核 | K05 平滑尺度与细节保留 | 固定灰度阈值，比较三种核尺寸下噪点、细线与亮区的变化。 | [讲5](../backend/mvstudy/domains/cases/course_v1/preprocess/lesson.md#L5) · [讲8](../backend/mvstudy/domains/cases/course_v1/preprocess/lesson.md#L8) · [练1](../backend/mvstudy/domains/cases/course_v1/preprocess/exercise.txt#L1) |
| 用 | K09 灰度阈值分割 | 比较的是平滑后的灰度，条件为 ≥ threshold；不能直接按原图灰度判定。 | [讲5](../backend/mvstudy/domains/cases/course_v1/preprocess/lesson.md#L5) · [例13](../backend/mvstudy/domains/cases/course_v1/preprocess/example.py#L13) |
| 用 | K10 二值掩膜与前景极性 | 输出 0/255 掩膜，按白色前景像素数比较结果。 | [例13](../backend/mvstudy/domains/cases/course_v1/preprocess/example.py#L13) · [练1](../backend/mvstudy/domains/cases/course_v1/preprocess/exercise.txt#L1) |
| 辨 · 跨案对照 | K17 形态学开运算 | 两案都能减小孤立亮点的影响；此处先平滑灰度，08 是在前景上做开运算。 | [讲8](../backend/mvstudy/domains/cases/course_v1/preprocess/lesson.md#L8) · [08 讲5](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L5) |

### 02 棋盘格内角点检测 · `cv-02-camera-calib`

几何测量 · 入门 · [练习](../backend/mvstudy/domains/cases/course_v1/camera-calib/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/camera-calib/example.py)　**范围**：只标记棋盘内角点，不估计相机内参，也不找任意角点。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K03 棋盘格内角点 | 网格按内交点列、行传参；还需与实物点配对才能继续标定。 | [讲2](../backend/mvstudy/domains/cases/course_v1/camera-calib/lesson.md#L2) · [讲5](../backend/mvstudy/domains/cases/course_v1/camera-calib/lesson.md#L5) · [练1](../backend/mvstudy/domains/cases/course_v1/camera-calib/exercise.txt#L1) |
| 用 | K01 图像像素坐标 | 补白 8 像素后，检测坐标减去偏移再画回原图。 | [讲5](../backend/mvstudy/domains/cases/course_v1/camera-calib/lesson.md#L5) |

### 03 居中标注与像素坐标 · `cv-03-image-annotate`

数据标注 · 入门 · [练习](../backend/mvstudy/domains/cases/course_v1/image-annotate/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/image-annotate/example.py)　**范围**：按已知中心绘框，标签由用户指定，不搜索目标或预测类别。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K01 图像像素坐标 | 先确定左上原点与两轴方向，再计算标注位置。 | [讲2](../backend/mvstudy/domains/cases/course_v1/image-annotate/lesson.md#L2) · [练1](../backend/mvstudy/domains/cases/course_v1/image-annotate/exercise.txt#L1) |
| 核 | K02 矩形框几何 | 从图像中心和框宽高推端点；本例 Pillow 矩形包含右下端点。 | [讲5](../backend/mvstudy/domains/cases/course_v1/image-annotate/lesson.md#L5) · [练1](../backend/mvstudy/domains/cases/course_v1/image-annotate/exercise.txt#L1) |

### 04 灰度阈值分割 · `cv-04-binary-segment`

图像分割 · 入门 · [练习](../backend/mvstudy/domains/cases/course_v1/binary-segment/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/binary-segment/example.py)　**范围**：输出区域掩膜，不提取边缘；反选不移动分界。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K09 灰度阈值分割 | 在原灰度上判断 ≥ threshold；练习用 150 与 151 检验等号的影响。 | [讲5](../backend/mvstudy/domains/cases/course_v1/binary-segment/lesson.md#L5) · [练1](../backend/mvstudy/domains/cases/course_v1/binary-segment/exercise.txt#L1) |
| 核 | K10 二值掩膜与前景极性 | 比较实心前景、反选与调高阈值；反选交换类别，不移动分界。 | [讲2](../backend/mvstudy/domains/cases/course_v1/binary-segment/lesson.md#L2) · [讲8](../backend/mvstudy/domains/cases/course_v1/binary-segment/lesson.md#L8) · [练1](../backend/mvstudy/domains/cases/course_v1/binary-segment/exercise.txt#L1) |

### 05 OCR 前处理：字符候选区 · `cv-05-template-ocr`

区域检测 · 进阶 · [练习](../backend/mvstudy/domains/cases/course_v1/template-ocr/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/template-ocr/example.py)　**范围**：框出字符候选，不读出文字；连通域面积不是矩形框面积。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K19 前景像素连通性 | 八邻域允许斜角相接的笔画连在一起；不把八邻域当作唯一规则。 | [讲2](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L2) |
| 核 | K20 连通域标记 | 给连通的前景编号，统计表第 0 行代表背景。 | [讲2](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L2) · [讲5](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L5) |
| 核 | K21 连通域像素面积 | min_area 检查单个区域的前景像素数，满足 ≥ 才保留，不能用框宽乘高代替。 | [讲5](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L5) · [例16](../backend/mvstudy/domains/cases/course_v1/template-ocr/example.py#L16) · [例18](../backend/mvstudy/domains/cases/course_v1/template-ocr/example.py#L18) · [练1](../backend/mvstudy/domains/cases/course_v1/template-ocr/exercise.txt#L1) |
| 核 | K22 字符候选区定位 | 观察小亮点和细笔画是否被误筛；外框只定位候选字符。 | [讲8](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L8) · [练1](../backend/mvstudy/domains/cases/course_v1/template-ocr/exercise.txt#L1) |
| 用 | K02 矩形框几何 | 用统计得到的左上角和宽高绘框，与 03 给定中心的来源不同。 | [讲5](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L5) · [例19](../backend/mvstudy/domains/cases/course_v1/template-ocr/example.py#L19) · [03 讲5](../backend/mvstudy/domains/cases/course_v1/image-annotate/lesson.md#L5) |
| 用 | K09 灰度阈值分割 | 先自动选出阈值再切分灰度；阈值不是 min_area。 | [讲2](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L2) · [例12](../backend/mvstudy/domains/cases/course_v1/template-ocr/example.py#L12) |
| 用 | K10 二值掩膜与前景极性 | 先确定前景极性，再给二值掩膜中的前景编号。 | [讲5](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L5) · [例11](../backend/mvstudy/domains/cases/course_v1/template-ocr/example.py#L11) · [例13](../backend/mvstudy/domains/cases/course_v1/template-ocr/example.py#L13) |
| 用 | K11 大津法自动选阈 | Otsu 从灰度分布选阈；此处没有推导选阈准则或单独比较选阈算法。 | [讲2](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L2) · [例12](../backend/mvstudy/domains/cases/course_v1/template-ocr/example.py#L12) |
| 前 · 先修建议 | K06 灰度直方图 | 若不理解“从分布选阈”，先看 10 如何统计各灰度出现次数。 | [讲2](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L2) · [10 讲2](../backend/mvstudy/domains/cases/course_v1/equalize/lesson.md#L2) |
| 辨 · 跨案对照 | K24 轮廓几何面积 | 同名 min_area 在 15 比较轮廓多边形面积，不能把那一案的数值直接搬来。 | [讲5](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L5) · [15 讲5](../backend/mvstudy/domains/cases/course_v1/contours/lesson.md#L5) |

### 06 Sobel 方向梯度 · `cv-06-sobel`

边缘检测 · 入门 · [练习](../backend/mvstudy/domains/cases/course_v1/sobel/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/sobel/example.py)　**范围**：导数方向不是边缘的延伸方向，阈值也不是原图灰度。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K25 图像梯度 | 比较窗格内部和跨过边界时的响应，区分变化率与亮度。 | [讲2](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md#L2) · [讲8](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md#L8) |
| 核 | K26 方向导数与边缘走向 | 改 x、y 观察窗框；沿 x 求变化，突出的是竖直边缘。 | [讲2](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md#L2) · [练1](../backend/mvstudy/domains/cases/course_v1/sobel/exercise.txt#L1) |
| 核 | K27 梯度幅值 | both 用横纵梯度的欧氏幅值，单方向用绝对值，白像素数不能直接相加。 | [讲5](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md#L5) · [例13](../backend/mvstudy/domains/cases/course_v1/sobel/example.py#L13) · [练1](../backend/mvstudy/domains/cases/course_v1/sobel/exercise.txt#L1) |
| 核 | K28 Sobel 算子 | 用 Sobel 分别求横纵导数；浮点结果保留符号和超过 255 的响应。 | [讲5](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md#L5) · [例11](../backend/mvstudy/domains/cases/course_v1/sobel/example.py#L11) · [例12](../backend/mvstudy/domains/cases/course_v1/sobel/example.py#L12) |
| 核 | K29 梯度响应筛选 | 达到阈值的响应才显示为白色；这里的 80 不是原图灰度。 | [讲5](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md#L5) · [讲8](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md#L8) · [例14](../backend/mvstudy/domains/cases/course_v1/sobel/example.py#L14) |

### 07 ORB 特征点检测 · `cv-07-orb`

局部特征 · 进阶 · [练习](../backend/mvstudy/domains/cases/course_v1/orb/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/orb/example.py)　**范围**：保留数是上限；不展示描述子，不做跨图匹配。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K35 局部特征的可区分性 | 比较平坦底色、均匀直线和图案转角，解释关键点的位置分布。 | [讲2](../backend/mvstudy/domains/cases/course_v1/orb/lesson.md#L2) · [讲8](../backend/mvstudy/domains/cases/course_v1/orb/lesson.md#L8) |
| 核 | K36 ORB 关键点检测 | 多尺度检测后按响应保留；max_features 是上限，近邻标记可能重叠。 | [讲5](../backend/mvstudy/domains/cases/course_v1/orb/lesson.md#L5) · [讲8](../backend/mvstudy/domains/cases/course_v1/orb/lesson.md#L8) · [练1](../backend/mvstudy/domains/cases/course_v1/orb/exercise.txt#L1) |
| 用 | K37 局部特征描述子 | 示例同时计算描述子，只画关键点；没有第二张图做匹配。 | [讲5](../backend/mvstudy/domains/cases/course_v1/orb/lesson.md#L5) · [例12](../backend/mvstudy/domains/cases/course_v1/orb/example.py#L12) · [例15](../backend/mvstudy/domains/cases/course_v1/orb/example.py#L15) |

### 08 形态学开闭运算 · `cv-08-morphology`

图像分割 · 入门 · [练习](../backend/mvstudy/domains/cases/course_v1/morphology/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/morphology/example.py)　**范围**：开运算可能去掉细线；清除白点与补黑缝是两个目标。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K14 形态学结构元素 | 以方形结构元素是否能放入白区解释细节去留，不是高斯滤波权重。 | [讲2](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L2) · [讲5](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L5) |
| 核 | K15 形态学腐蚀 | 白色前景要能容下结构元素；腐蚀是开、闭运算中的一个步骤。 | [讲2](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L2) · [讲5](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L5) |
| 核 | K16 形态学膨胀 | 膨胀扩张白色前景，与腐蚀的顺序决定组合操作。 | [讲2](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L2) · [讲5](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L5) |
| 核 | K17 形态学开运算 | 先腐蚀后膨胀；比较小白点与细线是否一起消失。 | [讲5](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L5) · [讲8](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L8) · [练1](../backend/mvstudy/domains/cases/course_v1/morphology/exercise.txt#L1) |
| 核 | K18 形态学闭运算 | 先膨胀后腐蚀，检查窄黑缝能否补上。 | [讲5](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L5) · [练1](../backend/mvstudy/domains/cases/course_v1/morphology/exercise.txt#L1) |
| 用 | K09 灰度阈值分割 | 按灰度大于零转成二值图，没有独立的阈值调节练习。 | [讲5](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L5) · [例11](../backend/mvstudy/domains/cases/course_v1/morphology/example.py#L11) |
| 用 | K10 二值掩膜与前景极性 | 非零为前景，图外按黑色处理；两种操作使用同一输入来比较。 | [讲5](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L5) |
| 辨 · 跨案对照 | K04 高斯滤波 | 这里的核定义邻域形状，不做 01 那种按距离加权的灰度平均。 | [讲5](../backend/mvstudy/domains/cases/course_v1/morphology/lesson.md#L5) · [01 讲2](../backend/mvstudy/domains/cases/course_v1/preprocess/lesson.md#L2) |

### 09 水平差分与双阈值 · `cv-09-edge`

边缘检测 · 入门 · [练习](../backend/mvstudy/domains/cases/course_v1/edge/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/edge/example.py)　**范围**：灰色表示弱响应等级，不做弱边追踪或边缘细化。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K30 水平邻点绝对差 | 取右邻与左邻灰度差的绝对值，首尾列缺邻点保持黑色。 | [讲2](../backend/mvstudy/domains/cases/course_v1/edge/lesson.md#L2) · [讲5](../backend/mvstudy/domains/cases/course_v1/edge/lesson.md#L5) · [练1](../backend/mvstudy/domains/cases/course_v1/edge/exercise.txt#L1) |
| 核 | K31 双阈值强弱分档 | 对差值分档：低于 low 为黑，达到 high 为白，中间为灰色 128。 | [讲5](../backend/mvstudy/domains/cases/course_v1/edge/lesson.md#L5) · [练1](../backend/mvstudy/domains/cases/course_v1/edge/exercise.txt#L1) |
| 用 | K26 方向导数与边缘走向 | 左右采样跨越竖边，上下沿响应弱，体现求差方向与边缘走向的关系。 | [讲2](../backend/mvstudy/domains/cases/course_v1/edge/lesson.md#L2) · [讲8](../backend/mvstudy/domains/cases/course_v1/edge/lesson.md#L8) |
| 辨 · 课内对照 | K33 滞后阈值与弱边追踪 | 明确未追踪弱边；灰色是输出等级，不表示已连接至强边。 | [讲8](../backend/mvstudy/domains/cases/course_v1/edge/lesson.md#L8) |
| 辨 · 课内对照 | K34 Canny 边缘检测 | 与 Canny 对照：这里只做水平差分和分档，没有细化与弱边追踪。 | [讲8](../backend/mvstudy/domains/cases/course_v1/edge/lesson.md#L8) |

### 10 直方图均衡化 · `cv-10-equalize`

图像增强 · 入门 · [练习](../backend/mvstudy/domains/cases/course_v1/equalize/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/equalize/example.py)　**范围**：仅做全局灰度均衡；拉大跨度不代表包含全部灰度级。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K06 灰度直方图 | 区分灰度频数、实际有多少个灰度级和最小到最大灰度的跨度。 | [讲2](../backend/mvstudy/domains/cases/course_v1/equalize/lesson.md#L2) · [练1](../backend/mvstudy/domains/cases/course_v1/equalize/exercise.txt#L1) |
| 核 | K07 全局直方图均衡化 | 根据累计比例重映射单通道灰度；增强已有差异不能找回缺失细节。 | [讲2](../backend/mvstudy/domains/cases/course_v1/equalize/lesson.md#L2) · [讲8](../backend/mvstudy/domains/cases/course_v1/equalize/lesson.md#L8) |
| 核 | K08 逐像素加权混合 | strength 控制均衡图的混合占比；练习用 0、50、100 对比灰度范围。 | [讲5](../backend/mvstudy/domains/cases/course_v1/equalize/lesson.md#L5) · [练1](../backend/mvstudy/domains/cases/course_v1/equalize/exercise.txt#L1) |

### 11 Canny 边缘检测 · `cv-11-canny`

边缘检测 · 进阶 · [练习](../backend/mvstudy/domains/cases/course_v1/canny/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/canny/example.py)　**范围**：最终只有黑白两色；示例没有额外的高斯预处理步骤。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K31 双阈值强弱分档 | 改动高低阈值，区分强响应起点和待判定的弱响应；分档只是中间步骤。 | [讲5](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L5) · [练1](../backend/mvstudy/domains/cases/course_v1/canny/exercise.txt#L1) |
| 核 | K33 滞后阈值与弱边追踪 | 比较同等强度的相连与孤立弱边，判断哪些能从强边接续。 | [讲5](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L5) · [讲8](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L8) · [练1](../backend/mvstudy/domains/cases/course_v1/canny/exercise.txt#L1) |
| 核 | K34 Canny 边缘检测 | 由梯度、细化和双阈值追踪得到黑白边缘图；示例直接调用 Canny。 | [讲2](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L2) · [讲8](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L8) · [例12](../backend/mvstudy/domains/cases/course_v1/canny/example.py#L12) |
| 用 | K25 图像梯度 | 先求梯度，再沿梯度方向判断局部峰值。 | [讲2](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L2) |
| 用 | K29 梯度响应筛选 | 阈值作用于梯度响应，不是每个像素的灰度。 | [讲5](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L5) |
| 用 | K32 边缘非极大值抑制 | 沿梯度方向抑制非局部最大响应；作为流程环节，没有独立开关。 | [讲2](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L2) |
| 前 · 先修建议 | K27 梯度幅值 | 若混淆响应强度与像素灰度，先借 06 理解幅值；两案的计算公式不必相同。 | [讲5](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L5) · [06 讲5](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md#L5) |
| 辨 · 课内对照 | K30 水平邻点绝对差 | 明确对照水平差分，Canny 输出不保留中间灰色档。 | [讲8](../backend/mvstudy/domains/cases/course_v1/canny/lesson.md#L8) |

### 12 概率霍夫线段检测 · `cv-12-hough-lines`

几何测量 · 进阶 · [练习](../backend/mvstudy/domains/cases/course_v1/hough-lines/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/hough-lines/example.py)　**范围**：只检测几何线段，不识别车道；同一条粗线可能检出两侧。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K40 霍夫参数空间投票 | 共线点给相近的 ρ、θ 参数投票；投票阈值与最短线段长度不同。 | [讲2](../backend/mvstudy/domains/cases/course_v1/hough-lines/lesson.md#L2) · [讲5](../backend/mvstudy/domains/cases/course_v1/hough-lines/lesson.md#L5) |
| 核 | K41 概率霍夫线段检测 | 对比 min_length 和 max_gap 的作用；长线段可能来自山脊，并不代表车道。 | [讲5](../backend/mvstudy/domains/cases/course_v1/hough-lines/lesson.md#L5) · [讲8](../backend/mvstudy/domains/cases/course_v1/hough-lines/lesson.md#L8) · [练1](../backend/mvstudy/domains/cases/course_v1/hough-lines/exercise.txt#L1) |
| 用 | K01 图像像素坐标 | 以两端点的像素坐标画回检测线段。 | [例18](../backend/mvstudy/domains/cases/course_v1/hough-lines/example.py#L18) · [例19](../backend/mvstudy/domains/cases/course_v1/hough-lines/example.py#L19) |
| 用 | K34 Canny 边缘检测 | 先用固定阈值 50、150 的 Canny 提取边缘，后续投票才是本案重点。 | [讲2](../backend/mvstudy/domains/cases/course_v1/hough-lines/lesson.md#L2) · [例11](../backend/mvstudy/domains/cases/course_v1/hough-lines/example.py#L11) |

### 13 Harris 角点响应 · `cv-13-harris`

局部特征 · 进阶 · [练习](../backend/mvstudy/domains/cases/course_v1/harris/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/harris/example.py)　**范围**：着色的是响应区域，不能把着色像素数当独立角点数。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K35 局部特征的可区分性 | 沿不同方向移动窗口，对比平坦区、直边和拐角的变化。 | [讲2](../backend/mvstudy/domains/cases/course_v1/harris/lesson.md#L2) |
| 核 | K38 Harris 角点响应 | 汇总邻域梯度，观察亮度不同的折角；着色像素数不等于角点数。 | [讲2](../backend/mvstudy/domains/cases/course_v1/harris/lesson.md#L2) · [讲5](../backend/mvstudy/domains/cases/course_v1/harris/lesson.md#L5) · [讲8](../backend/mvstudy/domains/cases/course_v1/harris/lesson.md#L8) · [练1](../backend/mvstudy/domains/cases/course_v1/harris/exercise.txt#L1) |
| 核 | K39 相对响应阈值 | quality 是最大正响应的百分比，严格高于界限才入选，不是保留点数的比例。 | [讲5](../backend/mvstudy/domains/cases/course_v1/harris/lesson.md#L5) · [例14](../backend/mvstudy/domains/cases/course_v1/harris/example.py#L14) · [练1](../backend/mvstudy/domains/cases/course_v1/harris/exercise.txt#L1) |
| 用 | K16 形态学膨胀 | 膨胀浮点响应图让小标记可见；这里不在二值掩膜上做开闭运算。 | [讲5](../backend/mvstudy/domains/cases/course_v1/harris/lesson.md#L5) · [例13](../backend/mvstudy/domains/cases/course_v1/harris/example.py#L13) |
| 用 | K25 图像梯度 | 汇总小窗口内的梯度，不直接按像素亮度挑选角点。 | [讲5](../backend/mvstudy/domains/cases/course_v1/harris/lesson.md#L5) |
| 前 · 先修建议 | K26 方向导数与边缘走向 | 若不理解直边为什么难定位，建议先对照 06 横纵方向的响应。 | [讲2](../backend/mvstudy/domains/cases/course_v1/harris/lesson.md#L2) · [06 讲2](../backend/mvstudy/domains/cases/course_v1/sobel/lesson.md#L2) |

### 14 HSV 颜色分割 · `cv-14-hsv-segment`

图像分割 · 入门 · [练习](../backend/mvstudy/domains/cases/course_v1/hsv-segment/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/hsv-segment/example.py)　**范围**：只满足色相不够，饱和度和明度还要过关。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K12 HSV 颜色空间 | 解释 H、S、V 含义；本例 RGB 转 OpenCV 八位 HSV，H 为 0–179，S/V 为 0–255。 | [讲2](../backend/mvstudy/domains/cases/course_v1/hsv-segment/lesson.md#L2) |
| 核 | K13 HSV 范围分割 | 三个闭区间同时满足才选中，明度下限固定为 50；比较色相与饱和度限制。 | [讲5](../backend/mvstudy/domains/cases/course_v1/hsv-segment/lesson.md#L5) · [讲8](../backend/mvstudy/domains/cases/course_v1/hsv-segment/lesson.md#L8) · [练1](../backend/mvstudy/domains/cases/course_v1/hsv-segment/exercise.txt#L1) |
| 用 | K10 二值掩膜与前景极性 | 输出 0/255 掩膜；要看入选位置，而非只看总白色面积。 | [讲5](../backend/mvstudy/domains/cases/course_v1/hsv-segment/lesson.md#L5) · [讲8](../backend/mvstudy/domains/cases/course_v1/hsv-segment/lesson.md#L8) |
| 辨 · 跨案对照 | K09 灰度阈值分割 | 04 依据单通道灰度分割，本案联合判断三个通道；不能当作三个灰度阈值。 | [讲5](../backend/mvstudy/domains/cases/course_v1/hsv-segment/lesson.md#L5) · [04 讲5](../backend/mvstudy/domains/cases/course_v1/binary-segment/lesson.md#L5) |

### 15 外轮廓与面积筛选 · `cv-15-contours`

区域检测 · 进阶 · [练习](../backend/mvstudy/domains/cases/course_v1/contours/exercise.txt#L1) · [示例](../backend/mvstudy/domains/cases/course_v1/contours/example.py)　**范围**：只跟踪最外层边界，包围面积包含内孔，不能直接代表净用料。

| 角色 | 知识点 | 关联说明 | 出处 |
| --- | --- | --- | --- |
| 核 | K23 外轮廓提取 | 只找最外层轮廓，内孔不形成另一个零件。 | [讲2](../backend/mvstudy/domains/cases/course_v1/contours/lesson.md#L2) · [讲8](../backend/mvstudy/domains/cases/course_v1/contours/lesson.md#L8) |
| 核 | K24 轮廓几何面积 | min_area 比较轮廓几何面积，满足 ≥ 才保留；仅看外轮廓时孔也在包围范围内。 | [讲5](../backend/mvstudy/domains/cases/course_v1/contours/lesson.md#L5) · [例13](../backend/mvstudy/domains/cases/course_v1/contours/example.py#L13) · [练1](../backend/mvstudy/domains/cases/course_v1/contours/exercise.txt#L1) |
| 用 | K09 灰度阈值分割 | 灰度必须严格大于 threshold 才置白；等于 127 的处理与 04 不同。 | [讲2](../backend/mvstudy/domains/cases/course_v1/contours/lesson.md#L2) · [04 讲5](../backend/mvstudy/domains/cases/course_v1/binary-segment/lesson.md#L5) |
| 用 | K10 二值掩膜与前景极性 | 先得到二值图，随后跟踪边界；最终画的是外轮廓。 | [讲2](../backend/mvstudy/domains/cases/course_v1/contours/lesson.md#L2) |
| 辨 · 跨案对照 | K21 连通域像素面积 | 15 明确不是数白像素；05 才对每个连通域按前景像素数筛选。 | [讲5](../backend/mvstudy/domains/cases/course_v1/contours/lesson.md#L5) · [05 讲5](../backend/mvstudy/domains/cases/course_v1/template-ocr/lesson.md#L5) |

## 后续修订规则

1. **新增或修订案例**：按新版本的可见讲义、示例、练习核对教学目标、实际步骤和输出边界。先匹配词典；仅参数值、比较符或调用方式变化时改关联说明，不增设概念。
2. **同步画像与索引**：先审定这一版的完整关联清单，再由同一清单生成画像中的知识点和反向矩阵。新版本少掉的关系不沿用；涉及另一案例的“前、辨”也要复核。历史版本单独保留，新版未核对时不拿旧证据冒充新版。
3. **检查是否可推荐**：案例与材料都须对提问者可读；只剩“前、辨”时不能推荐成讲授课。若没有“核”，明确区分流程示例与专题讲解。实际课程结论回到对应版本的材料，不能仅引用这张设计表。
