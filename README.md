<!-- auto-mas:i18n
{
  "display_name_i18n": {"zh_CN":"ok-ww 专项","en":"ok-ww adapter","ja":"ok-ww アダプター"},
  "description_i18n": {"zh_CN":"在 AUTO-MAS 中管理 ok-ww 托管与账号。","en":"Manage ok-ww instances and accounts in AUTO-MAS.","ja":"AUTO-MAS で ok-ww の実行設定とアカウントを管理します。"},
  "tags_i18n": {"zh_CN":["鸣潮","脚本适配"],"en":["Wuthering Waves","Script adapter"],"ja":["鳴潮","スクリプト"]}
}
-->

# AUTO-MAS ok-ww Adapter

本仓库用于将 AUTO-MAS 的鸣潮 ok-ww 专项迁移为独立插件。目前已配置构建和发布流程，现有用户继续使用 AUTO-MAS 内置的 Okww 专项。

## 发布

分支推送和拉取请求都会构建 wheel 和源码包。维护者准备发版时，更新 `pyproject.toml` 的版本和 `CHANGELOG.md`，再推送与版本一致的 `v<版本>` 标签。`publish.yml` 会校验包元数据，并通过 GitHub 的 `pypi` 环境将同一批构建产物上传至 PyPI。
