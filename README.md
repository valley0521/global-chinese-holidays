# 全球节日中文日历 | Global Chinese Holidays

面向 Apple 日历等客户端的单一合并订阅源，目标是覆盖 Nager.Date 支持国家/地区的公共假日、联合国及国际机构纪念日、主要文化节日、中国传统节日和经官方公告核验的中国放假日期。

公开订阅地址：`https://valley0521.github.io/global-chinese-holidays/global.ics`

## 设计原则

- 所有 `SUMMARY` 事件标题使用简体中文。国家假日标题包含国家/地区名；数据源原名和地区详情放在描述中。
- 节日按日期算法生成，默认覆盖执行年份前 1 年至后 10 年。
- 使用稳定 UID，避免每次重新生成都产生重复事件。
- ICS 使用 RFC 5545 日期型事件、独占式结束日期、UTF-8 字节折行和 CRLF。
- 农历节日按 `lunardate` 的真实换算结果生成；完整年度覆盖范围为公历 1901–2099。
- 中国传统农历节日与中国政府公布的法定放假日期分开处理；本日历不显示调休上班日。
- 对受观月影响的伊斯兰节日不提前写入确定日期；待确认日期不能伪装成精确值。

## 数据来源和范围

- **国家及地区公共假日：**每周从 Nager.Date API 同步其支持国家/地区的本年度和下一年度数据，只收录 `Public` 类型；同一国家/地区同一天的假日合并为一个事件。标题为“国家/地区名公共假日”，原始节日名称及地区放在描述中。
- **国际纪念日：**由 `data/international_days.json` 维护，记录简体中文名称和联合国/国际机构来源链接。
- **中国法定假日：**只在 `data/china_official_calendar.json` 中加入国务院办公厅公告明确列出的放假日期，并附官方公告链接；本日历不显示调休上班日。
- **中国农历传统节日：**由 `lunardate` 转换，采用已知日期回归测试；该依赖是预置年份数据表，不是实时天文历算。
- **其他文化节日：**保留有明确日期规则的精选事件；观月决定日期的宗教节日不会被标成确定日期。

全球没有单一完整的官方节日数据集。本项目的“全球全面版”是按这些来源可获得的数据逐步覆盖，不意味着覆盖所有国家、地方行政区、民族、宗教和民俗。Nager.Date 的覆盖边界及各地政府临时公告仍需核查。国家公共假日采用中文国家名通用标题，原名在事件描述里保留，避免未经审核的机器翻译。

## 本地生成

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -v
python src/calendar_generator.py
```

生成文件位于 `docs/global.ics`，同时生成 `docs/manifest.json`。国家公共假日同步器运行 `src/sync_public_holidays.py`；默认更新 UTC 当前年份和下一年份。

GitHub Actions 每周检查中国政府网的官方信息源。发现标题疑似涉及下一年度节假日安排时，会创建待审核 Issue，并在 `automation/china-notice-monitor` 分支记录候选公告链接；不会自动解析或发布日期。审核人核对通知正文后，才将放假日期写入 `data/china_official_calendar.json`。调休上班日不会写入或显示。

```json
{
  "notice_url": "https://www.gov.cn/...",
  "holidays": [{"date": "2027-01-01", "title": "元旦假期"}]
}
```

## 自动更新与部署

GitHub Actions 每周一 03:17 UTC、推送到 `main` 时以及手动触发时运行：同步 Nager.Date 本年和下一年的公共假日、执行测试、生成合并日历并部署 GitHub Pages。周度及手动运行还会监测中国政府网官方信息源，并为疑似年度假期公告创建审核 Issue。已同步数据和清单会提交回 `main`；最近一次有变更的公共假日差异发布在 `docs/changes.json`。规则类事件覆盖前 1 年至后 10 年；Nager.Date 的逐年公共假日只覆盖其 API 已提供的年份。

部署使用固定订阅地址 `https://valley0521.github.io/global-chinese-holidays/global.ics`。

首页地址为 `https://valley0521.github.io/global-chinese-holidays/`。

### iPhone 日历订阅

在 iPhone 打开 **日历 → 添加日历 → 添加订阅日历**，粘贴上面的 HTTPS 订阅地址并确认。ICS 使用 UTF-8、CRLF、日期型全天事件和独占式结束日期；事件 UID 按日期及标题稳定生成，刷新不会重复添加同一事件。iPhone 对订阅源的刷新时机由系统控制。

## 数据质量边界

- 传统农历节日由 `lunardate` 0.2.2 换算；其农历年份支持 1900–2099。为确保公历年首尾不漏掉跨年的腊月节日，完整公历年度仅支持 1901–2099；超出范围会明确报错，不会静默省略。未来数据未与香港天文台年度转换表自动对账。
- 测试使用真实换算依赖，并覆盖 2024–2027 年已知春节、端午节、中秋节日期以及跨年小年日期。
- 自动检查 ICS 的 CRLF、UTF-8 折行、稳定 UID 和全天事件结束日期。当前环境没有连接真实 iPhone；实际订阅界面与系统刷新行为仍应在目标设备上确认。
- 复活节按 Gregorian computus 计算。
- 中国法定假日数据需在国务院办公厅发布安排后人工审核录入；尚未录入的年份不会出现在中国法定假日类别中。RSS 监测只用于发现候选通知，通知源未提供机器可读日期时不会自动推断；调休上班日不收录。
- 伊斯兰历等受当地观月影响的节日不会提前发布为确定日期。
- 国家公共假日同步依赖 Nager.Date API。接口失败、国家代码没有简体中文名称或数据格式变化时，工作流会失败并停止部署，不会悄悄把英文国家名发布到标题中。

## 数据来源与技术参考

- `Nager.Date API`: https://date.nager.at/swagger/index.html — 国家/地区公共假日同步源。
- `联合国国际日`: https://www.un.org/en/observances/list-days-weeks — 国际纪念日来源清单。
- `香港天文台公历农历对照`: https://www.hko.gov.hk/en/gts/time/conversion.htm — 农历结果核对参考；当前尚未自动同步该表。
- `lunardate`: https://pypi.org/project/lunardate/ — 农历日期换算依赖。

## 许可证

本项目代码暂按 MIT License 发布。节日事实数据、第三方数据集与代码许可证应分别核查；引用第三方数据时必须保留其来源及许可证信息。
