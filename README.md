# 全球节日中文日历 | Global Chinese Holidays

一个面向 Apple 日历等客户端的简体中文节日订阅源。目标是精选常见国际节日与中国传统节日，以固定 ICS 地址持续发布，避免每年重新订阅。

> 当前为 MVP 原型。尚未部署为公开订阅服务；不要把仓库中的本地生成文件视为长期在线服务承诺。

## 设计原则

- 所有 `SUMMARY` 事件标题使用简体中文。
- 节日按日期算法生成，默认覆盖执行年份前 1 年至后 10 年。
- 使用稳定 UID，避免每次重新生成都产生重复事件。
- ICS 使用 RFC 5545 日期型事件、独占式结束日期、UTF-8 字节折行和 CRLF。
- 中国传统农历节日与中国政府公布的法定放假/调休安排分开处理。
- 对受观月影响的伊斯兰节日不提前写入确定日期；待确认日期不能伪装成精确值。

## 当前收录范围（MVP）

国际/文化：元旦、情人节、国际妇女节、愚人节、世界地球日、国际劳动节、世界环境日、母亲节、父亲节、美国感恩节、耶稣受难日、复活节、万圣节、平安夜、圣诞节、节礼日。

中国传统：春节、元宵节、端午节、七夕节、中元节、中秋节、重阳节、腊八节、北方小年、南方小年。

说明：母亲节/父亲节采用美国及许多国家常用规则；感恩节明确标注为美国感恩节。不同国家地区的同名节日可能采用不同日期。

## 本地生成

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python src/calendar_generator.py
```

生成文件位于 `docs/global.ics`，同时生成 `docs/manifest.json`。

## 自动更新与部署

GitHub Actions 每月自动重新生成未来 10 年的日历。将仓库推送到 GitHub 后，在 Settings → Pages 中选择从 `main` 分支的 `/docs` 目录部署，即可使用固定地址：

`https://<GitHub用户名>.github.io/<仓库名>/global.ics`

该地址只有在仓库实际创建并启用 Pages 后才有效。

## 数据质量边界

- 传统农历节日由 `lunardate` 换算；该库支持范围有限，不能据此宣称无限年份准确。
- 复活节按 Gregorian computus 计算。
- 伊斯兰历节日因地区观月可能出现日期偏差，MVP 暂不发布未经确认的精确日期。
- 中国法定放假和调休由国务院办公厅逐年公布，不能可靠地推算十年；应在公告发布后通过人工审核的数据文件补充。
- 当前国际节日名单是精选集合，不代表世界各国全部公共假日。

## 数据来源与技术参考

- `python-holidays`: https://github.com/vacanza/holidays — 国家及地区公共假日规则参考。
- `Nager.Date`: https://github.com/nager/Nager.Date — 国家/地区公共假日类型与待确认日期概念参考。
- `date-holidays`: https://github.com/commenthol/date-holidays — 多国家、地区、时区和历法规则参考。
- `icalendar`: https://github.com/collective/icalendar — RFC 5545 生成/解析实现参考。
- `lunardate`: https://pypi.org/project/lunardate/ — 农历日期换算依赖。

## 许可证

本项目代码暂按 MIT License 发布。节日事实数据、第三方数据集与代码许可证应分别核查；引用第三方数据时必须保留其来源及许可证信息。
