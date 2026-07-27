# Project Profile Rules

项目画像只保存可追溯的当前投影，不把目录命名或常见技术栈猜测写成确定事实。

- 项目名可由根目录名确定；
- Git revision 来自实际 `git rev-parse HEAD`，不可用时为空并标记 `unknown`；
- 语言由授权文件扩展名形成 `possible` 候选；
- framework 只在 package/build 配置中出现明确 dependency / plugin 时记录；
- layers、modules、critical flows、contracts、external systems 与 devices 没有直接证据时为空；
- 目录、import、文件名、README 宣传、TODO、mock 和 fixture 都不能升级为已实现能力；
- 每个候选记录 evidence path 和 `possible|unverified|review_required`；
- 项目根在持久文件中使用 `.`，避免写入机器特定绝对路径。

`project.agent-profile.json` 是项目级约束入口，不是 Scope Lock 或完成证据。
