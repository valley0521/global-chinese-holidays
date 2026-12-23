# 全球节日中文日历

一个合并的简体中文 ICS 订阅源：以 Apple 中国大陆官方节假日日历为基础，只补充 Apple 未覆盖的中国传统民俗日期、国际纪念日，以及重要的国际宗教和文化节日。

**固定订阅地址：** <https://valley0521.github.io/global-chinese-holidays/global.ics>

## 收录范围

1. **Apple 中国大陆官方日历**：每次构建时从 <https://calendars.icloud.com/holidays/cn_zh.ics> 获取。Apple 维护的中国节日、法定节假日、调休、二十四节气等事件直接沿用原始 VEVENT，不由本项目覆盖。
2. **联合国及专门机构国际纪念日**：精选联合国大会、UNESCO、WHO、FAO、ILO 等机构设立或认可的纪念日。`data/international_days.json` 为每项记录简体中文名称、官方名称、设立/认可机构、日期规则和官方来源。
3. **重要国际宗教与文化节日**：`data/cultural_days.json` 记录日期规则、传统/机构、地区属性和来源。美国感恩节等地区性节日会在标题中注明地区。
4. **Apple 未覆盖的中国民俗日期**：`data/chinese_observances.json` 补充农历传统节日、南北小年、中国教师节、丰收节、三伏和冬季数九等。农历日期使用 `lunardate` 转换；节气日期优先读取 Apple，缺失年份才用太阳视黄经近似求取。三伏按庚日规则计算，数九从冬至当天起算。
5. **单一合并订阅**：每次构建将 Apple 原始事件与去重后的补充事件合并为一个 ICS，保持现有固定订阅地址。

Apple 源中的事件属性、名称、UID、日期及重复规则会保留。项目只补充 Apple 未覆盖的事件，并按标题规范化规则去重；不会收录全球各国完整公共假日清单。

## 日期与来源原则

- 新增事件标题必须是简体中文；数据项必须有官方/通用名称、来源机构、日期规则和 HTTPS 来源。
- 日期固定的纪念日按固定日期生成；复活节按西方教会公历算法计算，并注明东方教会日期可能不同。
- 伊斯兰节日按算术伊斯兰历推算，标题标注“推算”，说明当地观月结果可能造成约一天差异。
- 排灯节使用印度当地新月近似推算，标题标注“日期估算”，以当地历书和宗教机构公告为准。
- 犹太节日按希伯来历换算；描述注明节期从所列日期日落开始。
- 中国传统节日按农历换算；三伏、数九和农民丰收节按其传统规则或 Apple 节气日期生成，并在描述中说明规则。
- Apple 源下载或解析失败时构建失败，不会以本地旧副本或自算中国节日替代。

## 本地构建

需要 Python 3.10 或更新版本。依赖由 `requirements.txt` 固定。

```bash
python -m pip install -r requirements.txt
mkdir -p data
curl --compressed --fail --location \
  https://calendars.icloud.com/holidays/cn_zh.ics \
  --output data/apple_cn_holidays.ics
python -m unittest discover -s tests -v
python src/calendar_generator.py
```

生成的合并日历和来源清单位于 `docs/global.ics` 与 `docs/manifest.json`。Apple 原始下载文件被 Git 忽略，不会作为项目数据提交；它只在构建时作为基础输入。

## 自动构建与订阅

GitHub Actions 每周一 03:17 UTC、推送到 `main` 时及手动触发时重新获取 Apple 源、运行测试、合并事件并部署 GitHub Pages。生成文件会提交回 `main`；源文件不会提交。

在 iPhone 上打开 **日历 → 添加日历 → 添加订阅日历**，输入固定 HTTPS 订阅地址。日历采用全天日期事件和 RFC 5545 格式；Apple 源中的 UID 原样保留，补充事件 UID 稳定生成。订阅刷新时间由 iOS 控制。

## 目录结构

| 路径 | 用途 |
| --- | --- |
| `data/international_days.json` | 联合国及专门机构纪念日 |
| `data/cultural_days.json` | 宗教、文化与地区性节日规则 |
| `data/chinese_observances.json` | Apple 未覆盖的中国农历节日、民俗日期及日期规则 |
| `requirements.txt` | 固定的农历换算依赖 |
| `src/calendar_generator.py` | Apple 源读取、去重、补充事件计算和 ICS 合并 |
| `.github/workflows/build.yml` | 定时构建与 Pages 部署 |
| `docs/global.ics` | 固定订阅地址发布的合并日历 |
| `docs/manifest.json` | 生成日期、Apple 源指纹及补充事件数量 |

节日事实和日期规则可能因地区或宗教传统不同而有差异；来源链接和描述用于说明采用的规则，不代表全球各地统一放假安排。
