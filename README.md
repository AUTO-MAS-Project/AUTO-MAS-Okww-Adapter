<!-- auto-mas:i18n
{
  "display_name_i18n": {"de_DE":"ok-ww-Adapter","sv_SE":"ok-ww-adapter","zh_TW":"ok-ww 專項","zh_CN":"ok-ww 专项","en":"ok-ww adapter","ja":"ok-ww アダプター"},
  "description_i18n": {"de_DE":"Verwaltet ok-ww-Instanzen und -Konten in AUTO-MAS.","sv_SE":"Hantera ok-ww-instanser och -konton i AUTO-MAS.","zh_TW":"在 AUTO-MAS 中管理 ok-ww 託管與帳號。","zh_CN":"在 AUTO-MAS 中管理 ok-ww 托管与账号。","en":"Manage ok-ww instances and accounts in AUTO-MAS.","ja":"AUTO-MAS で ok-ww の実行設定とアカウントを管理します。"},
  "tags_i18n": {"de_DE":["Wuthering Waves","Skriptadapter"],"sv_SE":["Wuthering Waves","Skriptadapter"],"zh_TW":["鳴潮","腳本轉接"],"zh_CN":["鸣潮","脚本适配"],"en":["Wuthering Waves","Script adapter"],"ja":["鳴潮","スクリプト"]}
}
-->

# AUTO-MAS ok-ww Adapter

本插件在 AUTO-MAS 中管理鸣潮 ok-ww 的托管、账号和计划，支持原生配置编辑、按账号或批次执行及配置恢复。发行包依赖 AUTO-MAS Core 5.x。仍内置 Okww 的宿主继续使用内置专项，升级到已迁移 Okww 的宿主后即可启用插件。已有托管沿用原配置；新用户在插件中心安装后，从托管页选择现有 ok-ww 安装目录。

选择 ok-ww 原生切号或批量切号时，默认参数会运行 `MultiAccountConfigTask`。如需自定义启动参数，请保留这个任务，以便 ok-ww 为每个账号记录结果。

插件图标来自 [ok-wuthering-waves](https://github.com/ok-oldking/ok-wuthering-waves)，沿用 AUTO-MAS 内置专项的图标。

## 发布

CI、演练和发布按插件声明的 `auto-mas-core` 依赖匹配主仓 SDK 标签。手动运行 `publish.yml` 可在 Windows 和 Linux 上严格验收，不会上传 PyPI。

默认分支推送和拉取请求都会构建 wheel 和源码包。维护者准备发版时，更新 `pyproject.toml` 的版本和 `CHANGELOG.md`，再推送与版本一致的 `v<版本>` 标签。`publish.yml` 会校验包元数据，并通过 GitHub 的 `pypi` 环境将同一批构建产物上传至 PyPI。
