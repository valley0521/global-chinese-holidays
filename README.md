# 全球节日中文日历 | Global Chinese Holidays

面向 Apple 日历等客户端的单一合并订阅源：联合国及其专门机构纪念日、中国传统节日、二十四节气、中国法定放假与调休、重要国际宗教文化节日。

公开订阅地址：`https://valley0521.github.io/global-chinese-holidays/global.ics`

## 设计原则

- 所有 `SUMMARY` 事件标题使用简体中文；明确地区属性的节日会标注国家或地区。
- 节日按日期算法或人工核验数据生成，默认覆盖执行年份前 1 年至后 10 年。
- 使用稳定 UID，避免每次重新生成都产生重复事件。
- ICS 使用 RFC 5545 日期型事件、独占式结束日期、UTF-8 字节折行和 CRLF。
- Apple 官方中国日历 `cn_zh.ics` 中出现的日期优先使用原始 DTSTART/DTEND，并展开源中支持的年度重复规则；源中没有的事件才使用本项目的规则计算。
- Apple 源未覆盖的农历节日按 `lunardate` 查表换算；未覆盖的二十四节气按太阳黄经计算。
- 中国传统农历节日与中国政府公布的法定放假及调休上班日分开处理。
- 对受观月影响的伊斯兰节日不提前写入确定日期；待确认日期不能伪装成精确值。

## 数据来源和范围

- **其他国家公共假日：**不收录。
- **国际纪念日：**由 `data/international_days.json` 维护，记录简体中文名称和联合国/国际机构来源链接。
- **Apple 中国日历：**每次工作流运行时从 `https://calendars.icloud.com/holidays/cn_zh.ics` 下载；相同标题（含已知中文别名）的项目内日期规则由 Apple 源覆盖，并保留源中的全天事件区间和年度重复日期。
- **中国法定假日：**只在 `data/china_official_calendar.json` 中加入国务院办公厅公告明确列出的放假日期，并附官方公告链接；本日历不显示调休上班日。
- **中国农历传统节日：**由 `lunardate` 转换，采用已知日期回归测试；该依赖是预置年份数据表，不是实时天文历算。
- **其他文化节日：**保留有明确日期规则的精选事件；观月决定日期的宗教节日不会被标成确定日期。

不收录中国以外国家的公共假日。其他国家地区节日只有在明确标注地区属性且属于重要国际宗教文化节日时才可能收录。

## 本地生成

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
python src/calendar_generator.py
```

生成文件位于 `docs/global.ics`，同时生成 `docs/manifest.json`。

GitHub Actions 每周检查中国政府网的官方信息源。发现标题疑似涉及下一年度节假日安排时，会创建待审核 Issue，并在 `automation/china-notice-monitor` 分支记录候选公告链接；不会自动解析或发布日期。审核人核对通知正文后，将放假日期和调休上班日分别写入 `data/china_official_calendar.json`。

```json
{
  "notice_url": "https://www.gov.cn/...",
  "holidays": [{"date": "2027-01-01", "title": "元旦假期"}],
  "make_up_working_days": [{"date": "2027-01-31", "description": "春节调休：周日上班。"}]
}
```

## 自动更新与部署

GitHub Actions 每周一 03:17 UTC、推送到 `main` 时以及手动触发时运行：先下载 Apple 官方中国日历，再执行测试、生成合并日历并部署 GitHub Pages。若 Apple 源无法下载或不是有效 ICS，本次发布会失败，不会以旧节气日期冒充已校准结果。周度及手动运行还会监测中国政府网官方信息源，并为疑似年度假期公告创建审核 Issue。已核验数据和清单会提交回 `main`。规则类事件覆盖前 1 年至后 10 年。

部署使用固定订阅地址 `https://valley0521.github.io/global-chinese-holidays/global.ics`。

首页地址为 `https://valley0521.github.io/global-chinese-holidays/`。

### iPhone 日历订阅

在 iPhone 打开 **日历 → 添加日历 → 添加订阅日历**，粘贴上面的 HTTPS 订阅地址并确认。ICS 使用 UTF-8、CRLF、日期型全天事件和独占式结束日期；事件 UID 按日期及标题稳定生成，刷新不会重复添加同一事件。iPhone 对订阅源的刷新时机由系统控制。

## 数据质量边界

- Apple 官方日历日期直接采纳；其未覆盖年份/节日才回退到项目算法。当前 Apple 源提供 2025–2029 年数据，超出其覆盖范围的节气使用原有太阳黄经算法。`lunardate` 0.2.2 支持农历年份 1900–2099。
- 测试使用真实换算依赖，并覆盖 2024–2027 年已知春节、端午节、中秋节日期以及跨年小年日期。
- 自动检查 ICS 的 CRLF、UTF-8 折行、稳定 UID 和全天事件结束日期。当前环境没有连接真实 iPhone；实际订阅界面与系统刷新行为仍应在目标设备上确认。
- 复活节按 Gregorian computus 计算。
- 中国法定假日数据需在国务院办公厅发布安排后人工审核录入；尚未录入的年份不会出现在中国法定假日类别中。监测只用于发现候选通知，通知源未提供机器可读日期时不会自动推断；调休上班日使用独立的“调休上班”事件收录。
- 伊斯兰历等受当地观月影响的节日不会提前发布为确定日期。

## 数据来源与技术参考

- `联合国国际日`: https://www.un.org/en/observances/list-days-weeks — 国际纪念日来源清单。
- `Apple 中国节日日历`: https://calendars.icloud.com/holidays/cn_zh.ics — 中国节日与节气日期优先基准。
- `香港天文台公历农历对照`: https://www.hko.gov.hk/en/gts/time/conversion.htm — 农历结果核对参考；当前尚未自动同步该表。
- `lunardate`: https://pypi.org/project/lunardate/ — 农历日期换算依赖。

## 许可证

本项目代码暂按 MIT License 发布。节日事实数据、第三方数据集与代码许可证应分别核查；引用第三方数据时必须保留其来源及许可证信息。
