# 分段与编号匹配 v3

在 Skill 目录执行，输入输出使用仓库外受限目录的绝对路径。先设置 umask 077。使用 Python 3、PyAV 19 和支持 libx264 的 FFmpeg 库。分段是视频轨分析副本，音频留在原片。保留原始视频，用原片复核证据。

## 分段

    python3 scripts/split_video.py "$VIDEO" "$NEW_DIR"

整场按原始显示时间戳从首帧起每 600 秒实际写一份 MP4，左闭右开，保留非空尾段。不预设总时长、段数、帧率或评论上限。仅试跑时先按指定区间取样并另记原片偏移。先检查空间，输出为高保真分析副本，可能大于原片。失败时保留成功文件，未生成 manifest.json 不得认定完成。

逐段解码识别，按清单顺序逐一核查文件、解码帧数与时间起止，登记异常。原片相对秒数为 first_tick 乘 time_base 加片内相对首帧的播放秒数。原片零基帧号为 first_frame 加片内零基帧号。分段序号从 1 起，清单 index 从 0 起。保留相邻段首尾画面，合并边界持续显示的同一条，确认重发独立计数。所有片段完成后合并，按整场重算。不得把未处理区间当作零条。

## 读取编号库

    python3 scripts/roster.py --output "$PRIVATE/roster.json"

无快照参数时通过已授权的私有配置 TEAM_CODES_URL（完整全量接口地址）与 TEAM_SHARE_KEY（请求头）执行只读 GET。仅使用受信 HTTPS 或已配置的本机安全转发。禁止把凭据放到命令行、URL、日志、代码、对话或报表。若已有授权快照，直接将其作为下一步的输入。只保留 code、name、org、zone 及数量、更新时间、来源。全场使用同一版本，不写死总数。禁止将旧快照标为实时结果。未获名录时继续统计评论，归属及奖项注明缺少数据，不把所有编号判为不存在。

## 全场归队

    python3 scripts/roster.py --snapshot "$PRIVATE/roster.json" --events "$PRIVATE/events.json" --output "$PRIVATE/matched.json"

events.json 是整场去重后已确认评论的 JSON 数组。每条含 id、body 和 nickname_key。昵称按 NFKC 去空白，缺失、不可辨、多人折叠等不可归并者用 null。保留原文。仅在原帧证实尾部为 666 图标时传 confirmed_666_icon=true 和备选识别文本 alternates，备选也支持编号才允许剥离图标。匹配独立四或五位数字串，保留前导零。

comments 按 ID 回填数字与命中编号。users 按整场昵称归并，唯一命中才取 team.code、name、org、zone，多编号列候选并复核。ungrouped 逐条保留在用户数据库，单一命中仅作线索，不进排名和去重人数。合并后核对用户数据库评论次数之和与独立评论数。历史获奖台账是独立资料源，不能以在库推定获奖。

## 单次配置和复用

- Gmail 必须在实际执行的会话中可读，发件人和可信下载域名来自用户授权。模型和下载站点需要环境允许访问。不要把邮箱凭据发到任务里。TEAM_CODES_URL 是原赛事服务全量 /api/share/codes 的安全地址，TEAM_SHARE_KEY 以私有方式提供。只有明文公网地址时改用 TEAM_SNAPSHOT 所指的私有快照，未设置时自动查找个人目录 ~/.config/live-comment-analysis/roster.json。
- --snapshot 指向私有名录 JSON，字段 count、updated、rows。--previous 取上一实际场次导出的 metrics.json。--history 仅使用已核验的台账 JSON，含 pioneer_complete、first_complete 两个布尔值及 rows。每条含 type（先锋或首次达标）、code（字符串）、date（YYYY-MM-DD）、source（证据位置），可带 count、rank、note。缺少完整性依据时均用 false。只接受早于本场的记录，候选榜不能作为获奖库。上一场和历史资料不可用时不使用猜测值。
- --decisions 输入以事件 ID 为键的 JSON 对象，每项必须含 reason，说明证据位置和结论。可改 actor、body、kind、confirmed_666_icon。合并时在较晚 ID 下写 merge_into 指向保留的较早 ID，禁止合并链。独立重发写 reason 及 witness。界面杂字写 kind 为排除。人工核准匿名评论则保留 actor 为空，kind 为评论。未核准不得删行。
- 每日普通任务由代理调用 run.py，内部已串联切段、OCR、跨段跟踪、归队和报表。分步命令仅用于排查。每一帧检查评论区域的颜色变化，约每 400 毫秒进行基准 OCR，变化时加读并保留尾帧。上传报表时同时保留 proof 目录或提供受限证据包。不得将 OCR 采样次数描述成逐帧文字识别次数。
