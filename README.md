# 智新科技 · HA 更新連接器

讓智新安裝人員在 Home Assistant 完成本機配對，並為授權用戶取得核准的 AI 管家版本。此庫僅提供連接器。安裝連接器不會自動取得管家授權。

[在 Home Assistant 加入安裝庫](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FBossTsai%2Fzhixin-ha-connector)

## 安裝

1. 使用 HA OS 的管理員帳號，備份後開啟「設定 → 應用程式 → 安裝應用程式 → ⋮ → 儲存庫」。
2. 加入下方網址。請保留原寫法，不另加分支或副檔名。
3. 在「智新科技｜安裝服務」安裝「智新更新連接器」，啟動並開啟 Web UI。若已使用其他來源的連接器，請先洽安裝人員，避免重複配對。
4. 將 20 碼配對碼交給智新，收到 24 碼授權碼後，貼在同一頁下方按「驗證並啟用」。請勿公開配對碼、授權碼或主機資料。

```text
https://github.com/BossTsai/zhixin-ha-connector
```

**0.15.2 已內建更新站和公開驗證碼。** 直接更新原有連接器即可，已啟用者不需重新輸碼。啟用與下載須等智新開通服務。核發授權與版本供應另由智新確認。

支援有可辨識主機序號的 aarch64 與 amd64 裝置，優先驗證 Raspberry Pi 5。部分主機與虛擬機可能無法辨識。連接器可安裝的平台與管家支援的平台不同，管家目前限 aarch64。詳見[操作說明](zx_feed/DOCS.md)。

[聯絡智新科技 LINE · @160fjkst](https://line.me/R/ti/p/%40160fjkst)
