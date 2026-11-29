# OpenTenBase 分布式表 DDL 发布验收

`otb-ddl-guard` 是用于一张表的只读验收 CLI 和 Agent Skill。它以已经验收的协调节点或参考 schema 为基准，逐一连接候选 CN、DN 或发布影子 schema，检查列、约束及索引的定义。结构化报告区分已确认的差异与因连接、超时等原因尚未核验的端点。

## 快速开始

需要 Python 3.8+、OpenTenBase `psql` 和已配置的 libpq service。可从 [service 示例](demo/pg_service.conf.example) 创建自己的配置，替换主机、监听端口、用户名与数据库名，并沿用现有 libpq 认证。

```bash
export PGSERVICEFILE=/path/to/pg_service.conf
export OTB_PSQL=/path/to/opentenbase/bin/psql
python3 otb-ddl-guard/scripts/otb_ddl_guard.py \
  --table orders \
  --reference cn=otb_cn:orders_service \
  --candidate dn1=otb_dn1:orders_service \
  --candidate dn2=otb_dn2:orders_service
```

每个端点采用 `LABEL=SERVICE:SCHEMA`。同一 service 可用于比较两个不同 schema。JSON 的 `label` 是调用者指定的名称，`node` 是客户端实际连到的节点。加 `--format text` 输出终端摘要。Agent 可按 [SKILL.md](otb-ddl-guard/SKILL.md) 调用。要在支持 Agent Skills 的客户端中使用，按该客户端的安装方式放置整个 `otb-ddl-guard/` 目录，保留 `scripts/` 相对路径。

## 判定规则

| 退出码 | 状态           | 含义                                                   |
| --: | ------------ | ---------------------------------------------------- |
|   0 | `same`       | 请求的候选均可读取，已核对的定义相符                                   |
|   1 | `drift`      | 所有端点均可核验，至少有一项定义差异或候选表缺失                             |
|   2 | `incomplete` | 基准缺失或至少一个端点不可读。已经确认的差异仍在 `drift_found` 和 `changes` 中 |
|  64 | 参数错误         | 本次调用的参数无效                                            |

差异项说明对象类别、名称、增加或缺失情况，以及发生变化的属性。目录查询使用只读可重复读事务，逐端点执行。每个端点读到独立快照，进行中的 DDL 发布应在结束后复验。比较范围包括列的相对顺序、约束定义和校验状态，以及索引键、谓词和状态等。跨 schema 比对时，服务器反解析出的限定名也参与比较。分片策略、分区树、触发器、权限和数据内容属于其他验收范围。JSON 返回变化的属性名，不输出默认表达式、约束原文或原生连接错误文本。

## 验证与复现

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

实验脚本使用示例里的四个 service 别名。`otb_down` 应指向确认未监听的本机端口，用于模拟连接失败。脚本在隔离的实验数据库内新建两个 `ddl_guard_<运行名>_…` schema，并在候选表上演示修复 DDL。用新的运行名复跑。

```bash
export PGSERVICEFILE="$PWD/demo/pg_service.conf.example"
bash demo/run_demo.sh /tmp/otb-ddl-results sample01
```

- [实机演示记录](demo/演示记录.md)，含四次实测、原始 JSON 和两张控制台截图。
- [单元测试源码](tests/test_guard.py)与[实测断言](demo/verify_live.py)。
