# 2026 年节假日调休日历生成工具

本项目用于自动抓取国务院公布的 **2026 年部分节假日安排**，并可按需生成带有中国农历信息的订阅日历。运行脚本后可以得到以下文件：

- `holiday_schedule_2026.csv`：包含全年日历、调休标记，可直接作为数据源导入其他系统。
- `holiday_schedule_2026.ics`：可上传至互联网供 iPhone、Mac 等设备订阅，自动在日历中标注“休”“班”。
- `lunar_calendar_YYYY[_YYYY].ics`：按指定年份范围生成的农历日历，事件标题直接展示农历日期。

## 功能概览

- 从国务院官网抓取公告内容并解析节假日、调休信息。
- 生成包含全年 366 天的 CSV 文件，字段含义：
  - `日期`：公历日期，格式 `YYYY-MM-DD`。
  - `是否是工作`：官方安排是否需要上班（“是”/“否”）。
  - `是否是休息日`：官方安排是否休息（“是”/“否”）。
  - `是否需要调休`：与自然双休制度相比是否发生调整（“是”/“否”）。
- 基于调休信息生成 ICS 文件：
  - 工作日放假将创建全天事件，标题为“休”。
  - 双休日补班将创建全天事件，标题为“班”。
- 支持根据自定义起止年份生成农历日历 ICS，事件标题包含农历干支和日期，描述附带生肖等信息。

## 环境准备

1. 安装 Python 3.10 及以上版本。
2. 安装依赖：

   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows 使用 .venv\Scripts\activate
   pip install -r requirements.txt
   ```

## 快速开始

运行主脚本，自动完成抓取、CSV 与 ICS 生成：

```bash
python main.py
```

执行成功后，会在 `output/` 目录生成：

- `holiday_schedule_2026.csv`
- `holiday_schedule_2026.ics`
- 若额外指定农历参数，则会生成 `lunar_calendar_*.ics`

### 自定义参数

```bash
python main.py \
  --year 2026 \
  --url "https://www.gov.cn/zhengce/content/202511/content_7047090.htm" \
  --csv-path /absolute/path/to/holiday_schedule_2026.csv \
  --ics-path /absolute/path/to/holiday_schedule_2026.ics
```

### 生成农历日历 ICS

示例：生成 2024-2026 年的农历订阅日历：

```bash
python main.py \
  --lunar-start-year 2024 \
  --lunar-end-year 2026 \
  --lunar-ics-path /absolute/path/to/lunar_calendar_2024_2026.ics
```

- 若省略 `--lunar-end-year`，默认与 `--lunar-start-year` 相同。
- 若省略 `--lunar-ics-path`，文件会输出到 `output/lunar_calendar_{start}[_end].ics`。
- 农历换算依赖 `lunardate` 库，支持的公历范围约为 1900-2099 年，超出范围会抛出错误。

## 结果文件说明

### CSV

- 采用 UTF-8 with BOM 编码，Excel 打开无乱码。
- `是否需要调休 = 是` 的日期即为需要在日历中标注“休”或“班”的日期。
- 可自行追加列（例如节日名称）以满足内部系统需要。

### ICS

- 可上传至任意可公开访问的服务器，再在 iPhone 或 Mac 上通过“添加订阅日历”导入。
- 事件标题：
  - `休`：原计划工作日的放假安排。
  - `班`：双休日需要补班的日期。
- 事件描述包含对应节日及安排说明，便于快速确认来源。

### 农历 ICS

- 覆盖所选年份范围内的全部日期，每个日期都会生成一个全天事件。
- 事件标题示例：`农历甲辰年正月初一`。
- 描述中附带公历日期、农历干支年份以及生肖信息。
- 可与节假日 ICS 同时订阅，便于在系统日历中同时查看农历与调休安排。

## iPhone / Mac 订阅指南

1. 将 `holiday_schedule_2026.ics` 上传至可访问的 HTTPS 地址。
2. 在设备上打开“日历”应用：
   - iPhone：设置 → 日历 → 账户 → 添加账户 → 其他 → 添加已订阅的日历。
   - Mac：日历 → 文件 → 新建日历订阅。
3. 输入上传后的 ICS 链接并保存即可。

> 建议在服务器端设置合理的缓存时间（例如 24 小时），确保用户订阅后能够定期同步更新。

## 开发者提示

- 如未来公告结构发生变化，可调整 `main.py` 中的解析逻辑；建议先打印抓取段落确认结构再修改。
- 需要支持其他年份时，可通过 `--year` 参数切换；如 URL 变更请同时更新 `--url`。

## 许可证

本项目示例代码以 MIT License 发布，可自由用于企业或个人项目。

