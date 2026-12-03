# Family Recall · 家庭人物记忆

把同一句「妈妈喜欢喝什么茶？」分别交给孩子和妈妈，助手应该查两个人。Family Recall 是一个可独立安装的 Agent Skill，用已确认的家庭关系、昵称和当前说话人解析目标，再从本地 SQLite 取出这一轮可分享的资料。Python 3.8+，运行脚本只用标准库，无需配置模型 API。

| 谁在问 | 说了什么 | 虚构家庭中的结果 |
| --- | --- | --- |
| 小禾 | 妈妈喜欢喝什么茶？ | 林岚，茉莉花茶 |
| 林岚 | 妈妈喜欢喝什么茶？ | 周敏，普洱茶 |
| 小禾 | 外婆喜欢喝什么茶？ | 周敏，普洱茶 |
| 周敏 | 宝宝喜欢喝什么茶？ | 她这样叫过两个人，先问是小禾还是林岚 |
| 林岚 | 大家给我准备了什么礼物？ | 没有可以向她分享的礼物记录 |

## 跑一遍

在空目录执行以下命令。演示只会写入新建的临时目录。

```sh
git clone https://github.com/MetooLaziest/family-recall.git
cd family-recall
demo_dir=$(mktemp -d)
family() { python3 scripts/family.py --db "$demo_dir/demo.sqlite3" "$@"; }
family demo
family recall --speaker he 茶 妈妈
family recall --speaker lan 茶 妈妈
family resolve --speaker he 爸爸 老婆
family recall --speaker min 茶 宝宝
family recall --speaker lan 礼物 我
python3 -m unittest discover -s tests -v
```

每条命令都重新打开同一数据库。所以即使换进程、换会话，已经确认的「外婆的女儿」「奶奶的媳妇」仍能指向同一个人物。丢失说话人、路径未知、昵称重名和查无可见记忆分别有对应的返回结果。

## 两个人记得的口味不一样

接着运行上面的虚构演示。小禾在六月说妈妈爱喝茉莉花茶，七月林岚亲口说自己改喝普洱。

```sh
family remember he lan 茶 茉莉花茶 --audience family --said-at 2026-06-01T09:00:00+08:00
family remember lan lan 茶 普洱茶 --audience family --said-at 2026-07-02T14:00:00+08:00
family recall --speaker he 茶 妈妈
```

助手可以答：「你六月说过妈妈喜欢茉莉花茶。她自己七月说现在喝普洱，如果是这次给她买，我会选普洱。」返回的每条记录都带来源姓名、来源与描述对象的关系、发言时间。这里的时间指说出这句话的时间。来自不同家庭成员的说法可以并存，同一来源和可见范围只保留该主题的当前值。

旧版 SQLite 文件首次打开时会自动补上时间列。没有发言时间的旧记录返回 `said_at: null`。实时记录默认使用写入当下的时间，补录历史对话请传入带时区的时间，或明确指定 `--said-at unknown`。

## 作为 Skill 使用

将此仓库克隆到支持本地 Agent Skills 的宿主的技能目录。例如在支持项目级技能的 Codex 项目根目录执行：

```sh
mkdir -p .agents/skills
git clone https://github.com/MetooLaziest/family-recall.git .agents/skills/family-recall
```

重新打开项目会话，调用 `$family-recall`。例如：「使用刚才的虚构家庭数据库（提供路径）。现在是小禾在说话，我爸爸的老婆喜欢喝什么茶？」宿主需要能执行 Python 脚本，并提供家庭数据库路径。其他模型也可以直接调用 CLI，读取 JSON。命令和对话规则见 [SKILL.md](SKILL.md)。

## 接自己的家庭

每个家庭单独使用一个数据库文件，放在版本库之外。先建人物，再登记确认过的关系。例如在选好的数据库上依次执行 `person child 孩子`、`person parent 家长`、`link child 妈妈 parent`。同一个昵称可登记给多个人。把自然语言拆为路径、选择主题键、向用户澄清由宿主 LLM 完成。首版提供精确主题查询，不自动从聊天记录推断亲属关系。

**对话者和听众分开处理。** 每轮重新传入说话人的稳定 ID。共享设备的默认模式只返回家庭可见事实。只有宿主已验证听众身份且确认当前是单人私密对话，才为该次调用注入环境变量 `FAMILY_RECALL_VIEWER`。切换听众时清除该变量，并隔离先前的私密模型上下文。私密读过滤针对正常 CLI 查询；能读取数据库文件或任意设置宿主环境的人仍可访问底层数据。部署者负责设备身份、文件权限和备份。

源码采用 [MIT 许可证](LICENSE)。演示人物和记忆均为虚构。
