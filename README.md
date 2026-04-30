# 多功能圖片影音製作器 V4.3

這是一個 Windows 桌面工具，可將多張圖片、影片片段、個別音訊、背景音樂、轉場與字幕合成為 MP4 影片。

本專案已準備好打包為單一 exe：

- exe 內含 `ffmpeg`、`ffprobe` 與必要 DLL
- exe 內含中文字型 `NotoSansTC-VF.ttf`
- exe 使用 Windows 圖示 `assets/app.ico`
- exe 啟動與匯出影片時不顯示 CMD 視窗
- 匯出進度以程式介面上的進度條顯示

## 一、一般使用者下載後怎麼用

如果已經取得 `dist\多功能圖片影音製作器V4.3.exe`：

1. 將 exe 放到想要輸出影片的資料夾。
2. 直接雙擊 `多功能圖片影音製作器V4.3.exe`。
3. 第一次啟動單檔 exe 可能需要等待數秒，因為程式會先解壓縮內含資源到系統暫存資料夾。
4. 匯出的影片會輸出在 exe 執行時所在資料夾，檔名為 `output_video.mp4`。

不需要另外安裝 Python、ffmpeg 或中文字型。

## 二、安裝 Python 與相關套件教學

以下步驟是給要修改程式或自行重新打包 exe 的使用者。

### 1. 安裝 Python

1. 到 Python 官方網站下載 Windows 64-bit 安裝程式：<https://www.python.org/downloads/windows/>
2. 建議安裝 Python 3.11 或 Python 3.13 64-bit。
3. 執行安裝程式時，務必勾選 `Add python.exe to PATH`。
4. 選擇 `Install Now`。
5. 安裝完成後開啟 PowerShell，輸入：

```powershell
python --version
```

如果看到類似 `Python 3.13.5`，代表安裝成功。

### 2. 安裝套件

進入本專案資料夾：

```powershell
cd "P:\Public Folder\html\python\圖片轉影片工具new"
```

安裝必要套件：

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`requirements.txt` 內含：

- `PyQt5`：桌面圖形介面
- `pyinstaller`：打包 exe
- `Pillow`：製作與維護圖示資源

### 3. 測試 Python 原始碼可執行

```powershell
python ".\多功能圖片影音製作器for_exe_加字幕C槽V4.py"
```

如果視窗正常開啟，代表 Python 環境與套件正常。

## 三、重新打包 exe 教學

本專案已包含打包所需資源：

- `ico.png`：程式視窗圖示
- `assets/app.ico`：exe 檔案圖示
- `ffmpeg/bin/`：ffmpeg、ffprobe 與 DLL
- `fonts/NotoSansTC-VF.ttf`：字幕用中文字型
- `licenses/`：第三方元件授權文字
- `多功能圖片影音製作器V4.3.spec`：PyInstaller 打包設定
- `build_exe.ps1`：一鍵打包腳本

### 方法 A：使用一鍵打包腳本

在 PowerShell 進入專案資料夾後執行：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\build_exe.ps1
```

完成後 exe 會在：

```text
dist\多功能圖片影音製作器V4.3.exe
```

### 方法 B：手動執行 PyInstaller

```powershell
python -m PyInstaller --clean --noconfirm ".\多功能圖片影音製作器V4.3.spec"
```

打包設定重點：

- `console=False`：不開 CMD 視窗
- `icon=assets/app.ico`：套用 exe 圖示
- `ffmpeg/bin` 被加入 `binaries`：讓 exe 內含 ffmpeg 與 DLL
- `fonts/NotoSansTC-VF.ttf` 被加入 `datas`：讓字幕不依賴其他電腦的中文字型

## 四、軟體使用教學

### 1. 開啟或建立專案

- `開啟新檔`：清空目前圖片、影片、音樂與設定。
- `開啟舊檔`：讀取先前儲存的 `.json` 專案。
- `另存新檔`：將目前素材路徑與設定儲存成 `.json`。

注意：專案檔保存的是素材路徑，不會把圖片、影片、音樂複製進專案檔。若搬到其他電腦，素材也要一起搬移並保持路徑可讀取。

### 2. 匯入圖片或影片

1. 使用介面上的圖片/影片匯入功能加入素材。
2. 每個素材會顯示縮圖與順序。
3. 圖片可設定停留秒數。
4. 影片會依媒體長度處理，也可配合轉場規則調整。
5. 若要改變順序，可使用介面提供的排序操作。

### 3. 設定每張圖片的音訊與字幕

- 可替單張圖片上傳專屬音訊。
- 若該圖片有專屬音訊，字幕預設可使用音訊檔名。
- 也可以手動輸入字幕文字。
- 勾選字幕功能後，輸出影片會將字幕燒錄到畫面底部。
- 字幕顏色與大小可在介面中設定。

### 4. 加入背景音樂

1. 匯入一個或多個背景音樂檔。
2. 可設定音樂開始與結束時間。
3. 可調整背景音樂音量。
4. 多段背景音樂會依序合併後再與影片混音。

### 5. 設定比例、解析度與轉場

可選擇：

- 影片比例：`16:9` 或 `4:3`
- 解析度：`480P`、`720P`、`1080P`、`2K`、`4K`
- 轉場：無轉場或多種 ffmpeg xfade 轉場

解析度越高，輸出時間越久，檔案也越大。

### 6. 匯出影片

1. 確認至少已匯入一個圖片或影片。
2. 按下匯出按鈕。
3. 匯出期間只看程式進度條，不會跳出 CMD 視窗。
4. 匯出完成後會顯示結果訊息。
5. 最終檔案會輸出為：

```text
output_video.mp4
```

如果同資料夾已存在 `output_video.mp4` 且正在被播放器開啟，請先關閉播放器再重新匯出。

## 五、常見問題

### exe 很大是正常的嗎？

正常。因為單一 exe 內含 Python 執行環境、PyQt5、ffmpeg、ffprobe、DLL 與中文字型。

### 第一次啟動比較慢？

正常。PyInstaller 單檔模式會先將內含資源解壓縮到暫存資料夾。

### 防毒軟體提示未知程式？

自行打包的 exe 沒有程式碼簽章時，Windows 或防毒軟體可能提示未知來源。若要公開發佈，建議使用程式碼簽章憑證簽署 exe。

### 字幕在其他電腦會不會缺字？

已將 `NotoSansTC-VF.ttf` 打包進 exe，程式會優先使用內含字型，降低其他電腦缺中文字型的問題。

### 為什麼沒有 CMD 視窗？

PyInstaller 使用 `console=False` 打包，程式內部呼叫 ffmpeg/ffprobe 時也使用 Windows 隱藏子程序參數，因此匯出時不會跳出額外 CMD 視窗。

## 六、第三方元件與授權

- ffmpeg：授權文字見 `licenses/FFmpeg-LICENSE.txt`
- Noto Sans TC：授權文字見 `licenses/NotoSansTC-LICENSE.txt`
- PyQt5、PyInstaller、Pillow：依各套件授權條款使用

若要對外公開散布 exe，請確認使用情境符合 ffmpeg build、PyQt5 與相關套件授權。
