# API Contract Archaeology Tracer（接口契约考古追踪器）

从生产日志中"考古"重建接口契约历史版本，标注每个版本的时间窗口和有效字段，像地质层一样追踪"谁先改的、什么时候改的"。

## 项目背景

在医院信息系统中，API 接口契约会随着业务需求、版本迭代而不断演变。当接口出现异常或需要追责时，往往需要回溯历史：某个字段是什么时候加的？谁先改的？这时候能有一个工具，从海量日志中"考古"出契约版本的演变历史，将极大提升信息科的排查效率。

## 核心功能

- **日志解析器**：支持 Nginx、Kong Gateway 等多种格式的日志解析
- **契约版本构建**：根据请求/响应的 JSON 结构自动推断契约版本
- **内容寻址哈希**：相同结构生成相同哈希，便于版本比较
- **版本树构建**：构建类似 git 的版本有向无环图（DAG）
- **时序对齐引擎**：按天/周/月切分时间窗口，检测版本切换点
- **差异检测器**：字段级别的新增/删除/修改对比
- **CLI 工具**：完整的命令行界面，支持 parse/build/diff/timeline/report 子命令
- **HTML 可视化报告**：可交互的时间轴和字段差异可视化

## 技术栈

- Python 3.10+
- Pydantic（数据模型）
- Click（CLI）
- Rich（彩色输出）
- Jinja2（模板）
- ECharts（可视化）
- SHA-256（内容寻址）

## 安装

```bash
pip install -r requirements.txt
```

## 使用方法

### 解析日志文件

```bash
python -m src.cli parse data/sample_nginx.log --format nginx -o parsed.json
```

### 构建契约版本树

```bash
python -m src.cli build parsed.json -o version_snapshots.json
```

### 对比两个版本

```bash
python -m src.cli diff <hash_a> <hash_b> --format detailed
```

### 输出时间轴

```bash
python -m src.cli timeline version_snapshots.json --window month
```

### 生成 HTML 报告

```bash
python -m src.cli report version_snapshots.json -o report.html
```

## 配置

编辑 `config.yaml` 修改各项配置：

### 日志格式配置

```yaml
log_format:
  nginx:
    pattern: '^(?P<ip>\S+) \S+ \S+ \[(?P<timestamp>[^\]]+)\] "(?P<method>\S+) (?P<path>\S+) \S+" (?P<status>\d+) (?P<body_size>\S+) "(?P<referer>[^"]*)" "(?P<user_agent>[^"]*)"'
    timestamp_format: "%d/%b/%Y:%H:%M:%S %z"
```

支持自定义正则表达式匹配 Nginx 日志各字段。

### 版本检测配置

```yaml
version_detection:
  major_version_threshold: 0.8   # 出现频率 > 80% 视为主导版本
  min_sample_count: 2            # 最少样本数
  hash_algorithm: "sha256"       # 内容寻址哈希算法
```

### 时间窗口配置

```yaml
timeline:
  default_window: "day"           # 默认按天切分
  timezone: "Asia/Shanghai"       # 时区设置
```

支持 hour/day/week/month 四种窗口粒度。

### 差异检测配置

```yaml
diff_detection:
  change_reasons:
    optional_to_required: "规范强化"
    new_field: "接口扩展"
    type_narrowing: "类型收窄"
```

自动推断变更原因：规范强化、接口扩展、类型收窄、字段重命名等。

## 输出格式解释

### parse 命令输出（parsed.json）

```json
{
  "line_number": 1,
  "timestamp": "2026-05-10T10:30:00",
  "source": "nginx",
  "parseable": true,
  "method": "POST",
  "path": "/api/patient",
  "status": 200,
  "body_size": 1024,
  "response_time": 35.5,
  "client_ip": "192.168.1.100",
  "request_body": { "name": "张三", "age": 45 },
  "response_body": { "id": "P001", "success": true }
}
```

### build 命令输出（version_snapshots.json）

```json
{
  "hash": "a1b2c3d4e5f6...",
  "timestamp_start": "2026-05-01T00:00:00",
  "timestamp_end": "2026-05-10T23:59:59",
  "field_count": 15,
  "sample_count": 128,
  "confidence": 0.95,
  "parent_hashes": ["previous_hash..."],
  "children_hashes": [],
  "fields": [
    {
      "path": "data.patient_id",
      "type": "string",
      "optional": false,
      "frequency": 1.0,
      "nested_fields": []
    }
  ]
}
```

### diff 命令输出（字段差异）

```
版本 A: a1b2c3d4 (2026-05-01 ~ 2026-05-05)
版本 B: e5f6g7h8 (2026-05-06 ~ 2026-05-10)

字段差异:
  + data.new_field       [新增] string
  - data.old_field       [删除] number
  ~ status               [修改] boolean → number

变更原因推断:
  + data.new_field: 接口扩展
  ~ status: 类型收窄
```

### timeline 命令输出（ASCII 时间轴）

```
● a1b2c3d4 [2026-05-01~05] 主导版本 15字段 128次
│
● e5f6g7h8 [2026-05-06~07] 主导版本 18字段 256次 ← 版本切换点
│
● i9j0k1l2 [2026-05-08~10] 主导版本 17字段 512次
```

## 常见问题 FAQ

**Q: 支持哪些日志格式？**
A: 目前支持 Nginx 标准格式（正则匹配）、Nginx JSON 格式、Kong Gateway JSON 格式。可通过 `config.yaml` 自定义正则扩展。

**Q: 如何处理解析失败的日志行？**
A: 解析失败的行会记录到 `skipped_lines.json`，包含行号和原始内容，便于人工排查。

**Q: 版本哈希相同意味着什么？**
A: 哈希相同表示字段结构完全一致（字段名、类型、嵌套关系均相同），无论实际发生时间相隔多久，都视为同一契约版本。

**Q: 如何判断是主导版本还是次要版本？**
A: 主导版本（major version）指在某个时间窗口内出现频率超过 `major_version_threshold`（默认 80%）的版本。

**Q: 可以对比任意两个版本吗？**
A: 可以。使用 `diff <hash_a> <hash_b>` 命令，输入哈希前 6 位即可定位版本。

**Q: 大文件处理会崩溃吗？**
A: 不会。采用流式解析（streaming），大文件分块读取，不一次性加载到内存。

**Q: 生成的 HTML 报告如何查看？**
A: 直接用浏览器打开 `report.html` 即可，支持缩放、版本节点点击跳转、字段差异展开折叠。

**Q: 如何自定义字段类型推断规则？**
A: 编辑 `config.yaml` 中的 `field_inference` 部分，可配置类型映射、字段名启发式规则（ID/时间/标志字段的命名模式）。

## 项目结构

```
api-contract-archaeology-tracer/
├── src/
│   ├── __init__.py
│   ├── models.py          # 数据模型
│   ├── parsers/           # 日志解析器
│   ├── contract_builder.py # 契约版本构建
│   ├── timeline_aligner.py # 时序对齐
│   ├── diff_detector.py   # 差异检测
│   └── cli.py             # CLI 入口
├── templates/
│   └── report.html        # HTML 报告模板
├── data/
│   └── sample_nginx.log   # 示例数据
├── scripts/
│   └── generate_sample_data.py
├── config.yaml
└── requirements.txt
```

## 适用场景

- 信息科接口维护：追踪接口字段变更历史
- 故障排查：定位"什么时候改的、谁改的"
- 版本回滚决策：了解每个版本的字段结构
- 接口文档同步：自动生成契约变更日志

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8sqaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |