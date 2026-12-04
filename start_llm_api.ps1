# 一键启动本地 LLM 服务（PowerShell）
# 训练完成后运行:  pwsh -File start_llm_api.ps1
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
& 'D:\conda_envs\llm\Scripts\llamafactory-cli.exe' api 'D:\python\music\python\api_config.yaml'
