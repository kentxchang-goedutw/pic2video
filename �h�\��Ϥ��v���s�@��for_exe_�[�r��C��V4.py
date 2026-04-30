import sys
import os
import subprocess
import shutil
import json
import webbrowser
import math
from PyQt5 import QtWidgets, QtCore, QtGui
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent
from PyQt5.QtCore import QUrl, QTimer

APP_VERSION = "V4.3"
APP_TITLE = f"多功能圖片影音製作器-影像、音樂與轉場自由搭配{APP_VERSION} (Made by 阿剛老師)"


class FFmpegError(RuntimeError):
    pass

if getattr(sys, 'frozen', False):
    # PyInstaller 將檔案解壓縮至這暫存目錄，將此路徑加入環境變數最前面
    os.environ['PATH'] = sys._MEIPASS + os.pathsep + os.environ['PATH']


def get_resource_path(relative_path):
    """
    取得打包內含資源檔的絕對路徑。
    如果是透過 PyInstaller 執行，找 sys._MEIPASS；若否，找目前資料夾。
    """
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


def add_internal_binary_paths():
    """讓打包後的 ffmpeg/ffprobe 與 DLL 可以從 exe 內部資源被找到。"""
    candidate_dirs = [
        get_resource_path(os.path.join("ffmpeg", "bin")),
        get_resource_path("ffmpeg"),
        get_resource_path("."),
    ]
    existing_dirs = [path for path in candidate_dirs if os.path.isdir(path)]
    if existing_dirs:
        os.environ["PATH"] = os.pathsep.join(existing_dirs + [os.environ.get("PATH", "")])


def hidden_subprocess_kwargs():
    """Windows GUI 版 exe 執行 ffmpeg 時不顯示額外 CMD 視窗。"""
    if os.name != "nt":
        return {}

    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = 0
    return {
        "startupinfo": startupinfo,
        "creationflags": subprocess.CREATE_NO_WINDOW,
    }


def run_media_command(cmd):
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        **hidden_subprocess_kwargs(),
    )


add_internal_binary_paths()


# 取得媒體檔案長度（秒），適用於影片/音訊
def get_media_duration(file_path):
    try:
        cmd = [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", file_path
        ]
        result = run_media_command(cmd)
        if result.returncode != 0:
            return None
        duration = float(result.stdout.strip())
        return duration
    except Exception:
        return None


def ceil_seconds(duration, default=1):
    try:
        return max(1, int(math.ceil(float(duration))))
    except Exception:
        return default


def run_ffmpeg(cmd, description):
    result = run_media_command(cmd)
    if result.returncode != 0:
        error_text = (result.stderr or result.stdout or "").strip()
        if len(error_text) > 2000:
            error_text = error_text[-2000:]
        raise FFmpegError(f"{description}失敗。\n\n指令：{' '.join(cmd)}\n\n錯誤訊息：\n{error_text}")
    return result


def concat_file_line(file_path):
    safe_path = os.path.abspath(file_path).replace("\\", "/").replace("'", "\\'")
    return f"file '{safe_path}'\n"


def ffmpeg_filter_escape(value):
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace(",", "\\,")
        .replace("%", "\\%")
        .replace("[", "\\[")
        .replace("]", "\\]")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def get_subtitle_font_path():
    candidates = [
        get_resource_path(os.path.join("fonts", "NotoSansTC-VF.ttf")),
        r"C:\Windows\Fonts\msjhbd.ttc",
        r"C:\Windows\Fonts\msjh.ttc",
        r"C:\Windows\Fonts\mingliu.ttc",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return candidates[0]


def build_video_filter(width, height, add_subtitle=False, subtitle_text="", subtitle_color="white", fontsize="20"):
    filter_chain = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2"
    if add_subtitle and subtitle_text:
        font_path = get_subtitle_font_path().replace("\\", "/")
        if len(font_path) > 1 and font_path[1] == ':':
            font_path = font_path[0] + '\\:' + font_path[2:]
        filter_chain += (
            f",drawtext=fontfile='{font_path}':text='{ffmpeg_filter_escape(subtitle_text)}':"
            f"fontcolor={subtitle_color}:fontsize={fontsize}:borderw=2:bordercolor=black:"
            "x=(w-text_w)/2:y=h-(text_h*2)"
        )
    return filter_chain


def media_has_audio(file_path):
    try:
        cmd = [
            "ffprobe", "-v", "error", "-select_streams", "a:0",
            "-show_entries", "stream=codec_type", "-of", "csv=p=0", file_path
        ]
        result = run_media_command(cmd)
        return result.returncode == 0 and bool(result.stdout.strip())
    except Exception:
        return False

# 修改後的 get_temp_dir()，以目前工作目錄作為基底
def get_temp_dir():
    base_dir = os.getcwd()  # 使用目前工作目錄
    temp_dir = os.path.join(base_dir, "temp")
    if not os.path.exists(temp_dir):
        os.makedirs(temp_dir)
    return temp_dir

# ===============================
# 自訂圖片/影片項目 Widget
# ===============================
class ImageItemWidget(QtWidgets.QWidget):
    removeRequested = QtCore.pyqtSignal()   # 通知移除
    audioUploaded = QtCore.pyqtSignal()       # 通知上傳音訊

    def __init__(self, file_path, default_duration=5, mainwindow=None, parent=None):
        super().__init__(parent)
        self.file_path = file_path  
        self.image_audio_path = None   
        self.mainwindow = mainwindow
        self.manual_subtitle = ""  # 儲存手動輸入的字幕文字
        
        ext = os.path.splitext(file_path)[1].lower()
        video_exts = ['.mp4', '.avi', '.mov', '.mkv']
        if ext in video_exts:
            self.is_video = True
            duration = get_media_duration(file_path) or default_duration
        else:
            self.is_video = False
            duration = default_duration
        self.base_duration = ceil_seconds(duration, default_duration)
        self.duration = self.base_duration

        main_layout = QtWidgets.QHBoxLayout(self)
        main_layout.setContentsMargins(5,5,5,5)

        # 預覽容器
        preview_container = QtWidgets.QWidget()
        preview_container.setFixedSize(80,60)
        stack_layout = QtWidgets.QStackedLayout(preview_container)
        stack_layout.setStackingMode(QtWidgets.QStackedLayout.StackAll)

        self.preview_label = QtWidgets.QLabel()
        self.preview_label.setFixedSize(80,60)
        pixmap = QtGui.QPixmap(file_path)
        if pixmap.isNull():
            pixmap = QtGui.QPixmap(80,60)
            pixmap.fill(QtGui.QColor("black"))
            painter = QtGui.QPainter(pixmap)
            painter.setPen(QtCore.Qt.white)
            painter.drawText(pixmap.rect(), QtCore.Qt.AlignCenter, "影片")
            painter.end()
        else:
            pixmap = pixmap.scaled(80,60, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        self.preview_label.setPixmap(pixmap)
        self.preview_label.setAlignment(QtCore.Qt.AlignCenter)
        stack_layout.addWidget(self.preview_label)

        self.seq_label = QtWidgets.QLabel("")
        self.seq_label.setStyleSheet("color: white; background-color: rgba(0,0,0,0.5); font-weight: bold; padding:2px;")
        self.seq_label.setAlignment(QtCore.Qt.AlignLeft|QtCore.Qt.AlignTop)
        stack_layout.addWidget(self.seq_label)
        self.seq_label.raise_()

        main_layout.addWidget(preview_container)

        # 資訊區塊
        info_layout = QtWidgets.QVBoxLayout()
        short_name = os.path.basename(file_path)[:15]
        self.file_label = QtWidgets.QLabel(short_name)
        self.file_label.setStyleSheet("font-weight: bold;")
        info_layout.addWidget(self.file_label)

        # 持續時間區
        duration_layout = QtWidgets.QHBoxLayout()
        duration_layout.addWidget(QtWidgets.QLabel("持續時間："))
        self.spinBox = QtWidgets.QSpinBox()
        self.spinBox.setMinimum(1)
        self.spinBox.setMaximum(3600)
        self.spinBox.setValue(self.duration)
        self.spinBox.setSuffix(" 秒")
        duration_layout.addWidget(self.spinBox)
        info_layout.addLayout(duration_layout)
        self.spinBox.valueChanged.connect(lambda v: setattr(self, 'duration', v))

        # 上傳音訊及字幕輸入區（同一區塊）
        audio_layout = QtWidgets.QHBoxLayout()
        self.btn_upload_audio = QtWidgets.QPushButton("🔊 上傳音訊")
        self.btn_upload_audio.clicked.connect(self.toggleAudio)
        audio_layout.addWidget(self.btn_upload_audio)
        # 建立用來顯示上傳後檔名的 label 與手動輸入字幕的 QLineEdit
        self.audio_label = QtWidgets.QLabel("")
        self.subtitle_edit = QtWidgets.QLineEdit()
        self.subtitle_edit.setPlaceholderText("請輸入字幕文字")
        self.subtitle_edit.editingFinished.connect(self.onSubtitleEditingFinished)
        audio_layout.addWidget(self.audio_label)
        audio_layout.addWidget(self.subtitle_edit)
        audio_layout.addStretch()
        info_layout.addLayout(audio_layout)
        # 初始狀態：都隱藏
        self.audio_label.setVisible(False)
        self.subtitle_edit.setVisible(False)

        if self.is_video:
            self.btn_upload_audio.setDisabled(True)
            self.btn_upload_audio.setText("影片不支援")
            self.spinBox.setDisabled(True)

        main_layout.addLayout(info_layout)
        main_layout.addStretch()

        self.btn_remove = QtWidgets.QPushButton("🗑️")
        self.btn_remove.setObjectName("dangerButton")
        self.btn_remove.clicked.connect(self.requestRemoval)
        main_layout.addWidget(self.btn_remove)

    def updateSubtitleDisplay(self):
        # 若有上傳音訊，則顯示音訊檔名；否則根據全域啟用字幕顯示手動輸入的 QLineEdit
        if self.image_audio_path:
            self.audio_label.setText(os.path.basename(self.image_audio_path))
            self.audio_label.setVisible(True)
            self.subtitle_edit.setVisible(False)
        else:
            if self.mainwindow and self.mainwindow.checkbox_subtitle.isChecked():
                self.audio_label.setVisible(False)
                self.subtitle_edit.setVisible(True)
            else:
                self.audio_label.setVisible(False)
                self.subtitle_edit.setVisible(False)

    def onSubtitleEditingFinished(self):
        # 當使用者離開 QLineEdit 時，更新手動輸入的字幕文字
        self.manual_subtitle = self.subtitle_edit.text().strip()

    def toggleAudio(self):
        if self.image_audio_path:
            self.removeAudio()
        else:
            self.uploadAudio()
        self.updateSubtitleDisplay()

    def uploadAudio(self):
        fd = QtWidgets.QFileDialog(self, "選擇圖片專屬音訊檔", "", "Audio Files (*.mp3 *.wav *.ogg)")
        fd.setFileMode(QtWidgets.QFileDialog.ExistingFile)
        if fd.exec_():
            audio_file = fd.selectedFiles()[0]
            duration = get_media_duration(audio_file)
            if duration is None:
                QtWidgets.QMessageBox.warning(self, "錯誤", "無法取得音訊長度！")
                return
            self.base_duration = ceil_seconds(duration)
            effective_duration = self.base_duration + 1 if self.mainwindow and self.mainwindow.combo_transition.currentText() != "無轉場" else self.base_duration
            self.spinBox.setValue(effective_duration)
            self.image_audio_path = audio_file
            self.btn_upload_audio.setText("❌ ")
            self.spinBox.setDisabled(True)
            self.audioUploaded.emit()
            self.updateSubtitleDisplay()

    def removeAudio(self):
        self.image_audio_path = None
        self.spinBox.setValue(self.base_duration)
        self.spinBox.setDisabled(False)
        self.btn_upload_audio.setText("🔊 上傳音訊")
        self.audioUploaded.emit()
        self.updateSubtitleDisplay()

    def requestRemoval(self):
        self.removeRequested.emit()

# ===============================
# 自訂背景音樂項目 Widget
# ===============================
class MusicItemWidget(QtWidgets.QWidget):
    removeRequested = QtCore.pyqtSignal()
    
    def __init__(self, music_path, parent=None):
        super().__init__(parent)
        self.music_path = music_path
        self.music_length = get_media_duration(music_path) or 0
        self.total_seconds = ceil_seconds(self.music_length) if self.music_length > 0 else 1
        layout = QtWidgets.QVBoxLayout(self)
        top_layout = QtWidgets.QHBoxLayout()
        short_name = os.path.basename(music_path)[:15]
        self.label = QtWidgets.QLabel(short_name)
        top_layout.addWidget(self.label)
        self.total_label = QtWidgets.QLabel(f"總長：{self.total_seconds} 秒")
        self.total_label.setObjectName("metaLabel")
        top_layout.addWidget(self.total_label)
        top_layout.addStretch()
        self.btn_remove = QtWidgets.QPushButton("🗑️")
        self.btn_remove.setObjectName("dangerButton")
        self.btn_remove.clicked.connect(self.requestRemoval)
        top_layout.addWidget(self.btn_remove)
        layout.addLayout(top_layout)
        
        interval_layout = QtWidgets.QHBoxLayout()
        interval_layout.addWidget(QtWidgets.QLabel("起始秒數："))
        self.startSpin = QtWidgets.QSpinBox()
        self.startSpin.setMinimum(0)
        self.startSpin.setMaximum(max(0, self.total_seconds - 1))
        self.startSpin.setValue(0)
        self.startSpin.setSuffix(" 秒")
        interval_layout.addWidget(self.startSpin)
        interval_layout.addWidget(QtWidgets.QLabel("結束秒數："))
        self.endSpin = QtWidgets.QSpinBox()
        self.endSpin.setMinimum(1)
        self.endSpin.setMaximum(self.total_seconds)
        self.endSpin.setValue(self.total_seconds)
        self.endSpin.setSuffix(" 秒")
        interval_layout.addWidget(self.endSpin)
        self.btn_preview = QtWidgets.QPushButton("▶️ 試聽")
        self.btn_preview.clicked.connect(self.previewSegment)
        interval_layout.addWidget(self.btn_preview)
        self.btn_stop = QtWidgets.QPushButton("⏹️ 停止")
        self.btn_stop.clicked.connect(self.stopSegment)
        interval_layout.addWidget(self.btn_stop)
        layout.addLayout(interval_layout)
        
        self.startSpin.valueChanged.connect(lambda v: self.endSpin.setMinimum(v+1))
        self.player = QMediaPlayer(self)
    
    def previewSegment(self):
        start_sec = self.startSpin.value()
        end_sec = self.endSpin.value()
        duration_ms = (end_sec - start_sec) * 1000
        url = QUrl.fromLocalFile(self.music_path)
        self.player.setMedia(QMediaContent(url))
        self.player.setPosition(start_sec * 1000)
        self.player.play()
        QTimer.singleShot(duration_ms, self.player.pause)
    
    def stopSegment(self):
        self.player.stop()
    
    def requestRemoval(self):
        self.removeRequested.emit()

# ===============================
# 支援滾動的訊息對話框
# ===============================
def showScrollableMessage(title, message, parent=None):
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle(title)
    layout = QtWidgets.QVBoxLayout(dlg)
    text_edit = QtWidgets.QTextEdit()
    text_edit.setReadOnly(True)
    text_edit.setText(message)
    layout.addWidget(text_edit)
    btn = QtWidgets.QPushButton("確定")
    btn.clicked.connect(dlg.accept)
    layout.addWidget(btn)
    dlg.resize(400,300)
    dlg.exec_()

# ===============================
# 主視窗
# ===============================
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        # --- 設定視窗圖示 ---
        icon_path = get_resource_path("ico.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QtGui.QIcon(icon_path))
        # ---------------------
        self.resize(950,720)
        self.central_widget = QtWidgets.QWidget()
        self.setCentralWidget(self.central_widget)
        if not self.check_ffmpeg():
            sys.exit(1)
        self.initUI()
        self.applyStyles()
        self.checkbox_subtitle.stateChanged.connect(self.onSubtitleCheckboxChanged)
    
    def onSubtitleCheckboxChanged(self):
        for i in range(self.imageListWidget.count()):
            widget = self.imageListWidget.itemWidget(self.imageListWidget.item(i))
            if widget:
                widget.updateSubtitleDisplay()
    
    def initUI(self):
        top_button_layout = QtWidgets.QHBoxLayout()
        self.btn_new = QtWidgets.QPushButton("🆕 開啟新檔")
        self.btn_new.clicked.connect(self.newProject)
        top_button_layout.addWidget(self.btn_new)
        
        self.btn_open = QtWidgets.QPushButton("📂 開啟舊檔")
        self.btn_open.clicked.connect(self.openProject)
        top_button_layout.addWidget(self.btn_open)
        
        self.btn_save = QtWidgets.QPushButton("💾 另存新檔")
        self.btn_save.clicked.connect(self.saveProject)
        top_button_layout.addWidget(self.btn_save)
        top_button_layout.addStretch()
        
        main_layout = QtWidgets.QVBoxLayout(self.central_widget)
        main_layout.addLayout(top_button_layout)
        
        media_layout = QtWidgets.QHBoxLayout()
        main_layout.addLayout(media_layout, 4)
        output_layout = QtWidgets.QVBoxLayout()
        main_layout.addLayout(output_layout, 1)
        
        image_group = QtWidgets.QGroupBox("圖片/影片設定")
        image_layout = QtWidgets.QVBoxLayout(image_group)
        
        all_duration_layout = QtWidgets.QHBoxLayout()
        all_duration_layout.addWidget(QtWidgets.QLabel("設定全部(僅適用於圖片)："))
        self.allDurationSpinBox = QtWidgets.QSpinBox()
        self.allDurationSpinBox.setMinimum(1)
        self.allDurationSpinBox.setMaximum(3600)
        self.allDurationSpinBox.setValue(7)
        self.allDurationSpinBox.setSuffix(" 秒")
        all_duration_layout.addWidget(self.allDurationSpinBox)
        btn_set_all = QtWidgets.QPushButton("⚙️ 設定全部")
        btn_set_all.clicked.connect(self.setAllDurations)
        all_duration_layout.addWidget(btn_set_all)
        all_duration_layout.addStretch()
        image_layout.addLayout(all_duration_layout)
        
        self.imageListWidget = QtWidgets.QListWidget()
        self.imageListWidget.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.imageListWidget.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        image_layout.addWidget(self.imageListWidget)
        btn_import_images = QtWidgets.QPushButton("🖼️/📹 匯入圖片/影片")
        btn_import_images.clicked.connect(self.importImages)
        image_layout.addWidget(btn_import_images)
        media_layout.addWidget(image_group)
        
        self.imageListWidget.model().rowsMoved.connect(self.updateImageSeq)
        
        music_group = QtWidgets.QGroupBox("音樂設定")
        music_layout = QtWidgets.QVBoxLayout(music_group)
        self.musicListWidget = QtWidgets.QListWidget()
        self.musicListWidget.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.musicListWidget.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        music_layout.addWidget(self.musicListWidget)
        btn_import_music = QtWidgets.QPushButton("🎵 匯入背景音樂")
        btn_import_music.clicked.connect(self.importMusic)
        music_layout.addWidget(btn_import_music)
        volume_layout = QtWidgets.QHBoxLayout()
        volume_layout.addWidget(QtWidgets.QLabel("音樂音量："))
        self.volumeSlider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.volumeSlider.setMinimum(0)
        self.volumeSlider.setMaximum(100)
        self.volumeSlider.setValue(100)
        volume_layout.addWidget(self.volumeSlider)
        self.volumeSpinBox = QtWidgets.QSpinBox()
        self.volumeSpinBox.setMinimum(0)
        self.volumeSpinBox.setMaximum(100)
        self.volumeSpinBox.setValue(100)
        volume_layout.addWidget(self.volumeSpinBox)
        self.volumeSlider.valueChanged.connect(lambda v: self.volumeSpinBox.setValue(v))
        self.volumeSpinBox.valueChanged.connect(lambda v: self.volumeSlider.setValue(v))
        music_layout.addLayout(volume_layout)
        # 啟用字幕與字體設定（新增字幕顏色選擇，放在字體大小設定的左方）
        subtitle_layout = QtWidgets.QHBoxLayout()
        self.checkbox_subtitle = QtWidgets.QCheckBox("啟用字幕")
        subtitle_layout.addWidget(self.checkbox_subtitle)
        subtitle_layout.addWidget(QtWidgets.QLabel("字幕顏色:"))
        self.combobox_fontcolor = QtWidgets.QComboBox()
        self.combobox_fontcolor.addItems(["白色", "黃色", "淡綠色", "粉紅色"])
        subtitle_layout.addWidget(self.combobox_fontcolor)
        subtitle_layout.addWidget(QtWidgets.QLabel("字幕文字大小:"))
        self.combobox_fontsize = QtWidgets.QComboBox()
        for size in range(20, 41):
            self.combobox_fontsize.addItem(str(size))
        self.combobox_fontsize.setCurrentText("20")
        subtitle_layout.addWidget(self.combobox_fontsize)
        subtitle_layout.addStretch()
        music_layout.addLayout(subtitle_layout)
        media_layout.addWidget(music_group)
        
        output_group = QtWidgets.QGroupBox("影片輸出設定")
        form_layout = QtWidgets.QFormLayout(output_group)
        ratio_layout = QtWidgets.QHBoxLayout()
        self.radio_16_9 = QtWidgets.QRadioButton("16:9")
        self.radio_16_9.setChecked(True)
        self.radio_4_3 = QtWidgets.QRadioButton("4:3")
        ratio_layout.addWidget(self.radio_16_9)
        ratio_layout.addWidget(self.radio_4_3)
        form_layout.addRow("比例：", ratio_layout)
        self.combo_resolution = QtWidgets.QComboBox()
        self.combo_resolution.addItems(["480P", "720P", "1080P", "2K", "4K"])
        form_layout.addRow("解析度：", self.combo_resolution)
        self.combo_transition = QtWidgets.QComboBox()
        # 轉場效果選項（移除「閃爍切換」）
        transition_options = [
            "無轉場",
            "重疊混合轉場",
            "向左滑入轉場",
            "擦除左側轉場",
            "圓形展開轉場",
            "像素化轉場",
            "黑色淡出",
            "白色淡出",
            "向上滑入",
            "向下滑入",
            "擦除右側"
        ]
        self.combo_transition.addItems(transition_options)
        form_layout.addRow("轉場效果：", self.combo_transition)
        self.combo_transition.currentIndexChanged.connect(self.updateGlobalSettings)
        
        output_layout.addWidget(output_group)
        output_layout.addStretch()
        
        self.btn_export = QtWidgets.QPushButton("🎞️ 匯出影片")
        self.btn_export.setMinimumHeight(40)
        self.btn_export.clicked.connect(self.exportVideo)
        output_layout.addWidget(self.btn_export)
    
    def applyStyles(self):
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #f3f7fb;
                color: #172033;
                font-size: 13px;
            }
            QGroupBox {
                font: bold 14px;
                color: #102033;
                border: 1px solid #9db7d3;
                border-radius: 6px;
                margin-top: 12px;
                background-color: #ffffff;
                padding-top: 8px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
                background-color: #ffffff;
                color: #102033;
            }
            QLabel, QCheckBox, QRadioButton {
                color: #172033;
            }
            QLabel#metaLabel {
                color: #53606f;
                font-weight: normal;
                padding-left: 8px;
            }
            QListWidget {
                background-color: #ffffff;
                color: #172033;
                border: 1px solid #b7c8da;
                border-radius: 4px;
                selection-background-color: #2f6fab;
                selection-color: #ffffff;
            }
            QListWidget::item {
                background-color: #ffffff;
                color: #172033;
                padding: 2px;
            }
            QListWidget::item:selected {
                background-color: #dbeafe;
                color: #102033;
            }
            QPushButton {
                background-color: #d7e8f8;
                color: #102033;
                border: 1px solid #8fb1d1;
                padding: 7px 10px;
                border-radius: 4px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #c4dcf2;
                border-color: #6d9fca;
            }
            QPushButton:pressed {
                background-color: #abcbe8;
            }
            QPushButton:disabled {
                background-color: #e5e9ef;
                color: #6f7a89;
                border-color: #ccd3dc;
            }
            QPushButton#dangerButton {
                background-color: #f06b6b;
                color: #ffffff;
                border-color: #cc4f4f;
            }
            QPushButton#dangerButton:hover {
                background-color: #df5c5c;
            }
            QLineEdit, QSpinBox, QComboBox, QTextEdit {
                background-color: #ffffff;
                color: #172033;
                border: 1px solid #aebfd1;
                border-radius: 4px;
                padding: 4px;
                selection-background-color: #2f6fab;
                selection-color: #ffffff;
            }
            QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {
                background-color: #e8edf3;
                color: #53606f;
            }
            QComboBox QAbstractItemView {
                background-color: #ffffff;
                color: #172033;
                selection-background-color: #dbeafe;
                selection-color: #102033;
                border: 1px solid #aebfd1;
            }
            QProgressDialog, QMessageBox, QDialog {
                background-color: #f3f7fb;
                color: #172033;
            }
            QSpinBox {
                max-width: 90px;
            }
            QSlider::groove:horizontal {
                background: #c7d7e8;
                height: 8px;
                border-radius: 4px;
            }
            QSlider::handle:horizontal {
                background: #2f6fab;
                width: 18px;
                margin: -5px 0;
                border-radius: 9px;
            }
        """)
    
    def setAllDurations(self):
        new_duration = self.allDurationSpinBox.value()
        for i in range(self.imageListWidget.count()):
            item = self.imageListWidget.item(i)
            widget = self.imageListWidget.itemWidget(item)
            if widget and not widget.image_audio_path and not widget.is_video:
                widget.base_duration = new_duration
                if self.combo_transition.currentText() != "無轉場":
                    widget.spinBox.setValue(new_duration + 1)
                    widget.duration = new_duration + 1
                else:
                    widget.spinBox.setValue(new_duration)
                    widget.duration = new_duration
                widget.spinBox.setDisabled(False)
    
    def newProject(self):
        self.imageListWidget.clear()
        self.musicListWidget.clear()
        self.allDurationSpinBox.setValue(7)
        self.volumeSlider.setValue(100)
        self.volumeSpinBox.setValue(100)
        self.radio_16_9.setChecked(True)
        self.combo_resolution.setCurrentText("480P")
        self.combo_transition.setCurrentText("無轉場")
    
    def importImages(self):
        fd = QtWidgets.QFileDialog(self, "選擇圖片/影片", "", "Images/Videos (*.png *.jpg *.jpeg *.bmp *.mp4 *.avi *.mov *.mkv)")
        fd.setFileMode(QtWidgets.QFileDialog.ExistingFiles)
        if fd.exec_():
            for path in fd.selectedFiles():
                self.addImageItem(path)
            self.updateImageSeq()
            self.updateGlobalSettings()
    
    def addImageItem(self, file_path):
        item = QtWidgets.QListWidgetItem()
        widget = ImageItemWidget(file_path, mainwindow=self)
        widget.removeRequested.connect(lambda w=widget: self.removeImageItem(w))
        widget.audioUploaded.connect(self.updateGlobalSettings)
        item.setSizeHint(widget.sizeHint())
        self.imageListWidget.addItem(item)
        self.imageListWidget.setItemWidget(item, widget)
        self.updateImageSeq()
    
    def removeImageItem(self, widget):
        for i in range(self.imageListWidget.count()):
            item = self.imageListWidget.item(i)
            if self.imageListWidget.itemWidget(item) == widget:
                self.imageListWidget.takeItem(i)
                break
        self.updateGlobalSettings()
        self.updateImageSeq()
    
    def updateImageSeq(self):
        for i in range(self.imageListWidget.count()):
            widget = self.imageListWidget.itemWidget(self.imageListWidget.item(i))
            if widget:
                widget.seq_label.setText(f"{i+1}.")
    
    def importMusic(self):
        fd = QtWidgets.QFileDialog(self, "選擇背景音樂檔", "", "Audio Files (*.mp3 *.wav *.ogg)")
        fd.setFileMode(QtWidgets.QFileDialog.ExistingFiles)
        if fd.exec_():
            for path in fd.selectedFiles():
                self.addMusicItem(path)
    
    def addMusicItem(self, music_path):
        item = QtWidgets.QListWidgetItem()
        widget = MusicItemWidget(music_path)
        widget.removeRequested.connect(lambda w=widget: self.removeMusicItem(w))
        item.setSizeHint(widget.sizeHint())
        self.musicListWidget.addItem(item)
        self.musicListWidget.setItemWidget(item, widget)
    
    def removeMusicItem(self, widget):
        for i in range(self.musicListWidget.count()):
            item = self.musicListWidget.item(i)
            if self.musicListWidget.itemWidget(item) == widget:
                self.musicListWidget.takeItem(i)
                break
    
    def updateGlobalSettings(self):
        for i in range(self.imageListWidget.count()):
            widget = self.imageListWidget.itemWidget(self.imageListWidget.item(i))
            if widget:
                if not widget.is_video:
                    if widget.image_audio_path:
                        if self.combo_transition.currentText() != "無轉場":
                            widget.spinBox.setValue(widget.base_duration + 1)
                            widget.duration = widget.base_duration + 1
                        else:
                            widget.spinBox.setValue(widget.base_duration)
                            widget.duration = widget.base_duration
                        widget.spinBox.setDisabled(True)
                    else:
                        if self.combo_transition.currentText() != "無轉場":
                            widget.spinBox.setValue(widget.base_duration + 1)
                            widget.duration = widget.base_duration + 1
                            widget.spinBox.setDisabled(True)
                        else:
                            widget.spinBox.setValue(widget.base_duration)
                            widget.duration = widget.base_duration
                            widget.spinBox.setDisabled(False)
                else:
                    widget.spinBox.setDisabled(True)
                widget.updateSubtitleDisplay()
    
    def check_ffmpeg(self):
        if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
            msg = ("系統中沒有找到 ffmpeg 與 ffprobe，請先安裝 ffmpeg。<br><br>"
                   "請參考以下文章進行安裝：<br>"
                   "<a href='https://kentxchang.blogspot.com/2024/12/ffmpegffmpeg.html'>https://kentxchang.blogspot.com/2024/12/ffmpegffmpeg.html</a>")
            box = QtWidgets.QMessageBox()
            box.setIcon(QtWidgets.QMessageBox.Warning)
            box.setWindowTitle("錯誤")
            box.setTextFormat(QtCore.Qt.RichText)
            box.setText(msg)
            box.exec_()
            return False
        return True
    
    def exportVideo(self):
        if not self.check_ffmpeg():
            return
        
        # 取得字幕顏色設定
        subtitle_color_mapping = {"白色": "white", "黃色": "yellow", "淡綠色": "lightgreen", "粉紅色": "pink"}
        subtitle_color = subtitle_color_mapping.get(self.combobox_fontcolor.currentText(), "white")
        
        image_items = []
        total_duration = 0
        for i in range(self.imageListWidget.count()):
            widget = self.imageListWidget.itemWidget(self.imageListWidget.item(i))
            if widget:
                if widget.image_audio_path:
                    subtitle_text = os.path.splitext(os.path.basename(widget.image_audio_path))[0]
                else:
                    subtitle_text = widget.subtitle_edit.text().strip()
                if widget.image_audio_path and self.combo_transition.currentText() != "無轉場":
                    current_duration = widget.spinBox.value()
                    widget.duration = current_duration
                    temp_dir = get_temp_dir()
                    silence_file = os.path.join(temp_dir, "silence0.5.mp3")
                    if not os.path.exists(silence_file):
                        cmd_silence = [
                            "ffmpeg", "-y",
                            "-f", "lavfi",
                            "-i", "anullsrc=r=44100:cl=stereo",
                            "-t", "0.5",
                            "-c:a", "libmp3lame",
                            silence_file
                        ]
                        run_ffmpeg(cmd_silence, "建立轉場靜音音訊")
                    new_audio_file = os.path.join(temp_dir, f"modified_audio_{i}.mp3")
                    cmd_concat_audio = [
                        "ffmpeg", "-y",
                        "-i", silence_file,
                        "-i", widget.image_audio_path,
                        "-i", silence_file,
                        "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1,aresample=44100[a]",
                        "-map", "[a]",
                        "-ac", "2",
                        "-ar", "44100",
                        "-c:a", "libmp3lame",
                        new_audio_file
                    ]
                    run_ffmpeg(cmd_concat_audio, "合成圖片專屬音訊")
                    image_items.append((widget.file_path, current_duration, new_audio_file, widget.is_video, subtitle_text))
                else:
                    current_duration = widget.spinBox.value()
                    widget.duration = current_duration
                    image_items.append((widget.file_path, current_duration, widget.image_audio_path, widget.is_video, subtitle_text))
                total_duration += widget.spinBox.value()
        
        if not image_items:
            QtWidgets.QMessageBox.warning(self, "警告", "請先匯入至少一個圖片/影片。")
            return
        
        trimmed_music_files = []
        for i in range(self.musicListWidget.count()):
            item = self.musicListWidget.item(i)
            widget = self.musicListWidget.itemWidget(item)
            if widget:
                start_sec = widget.startSpin.value()
                end_sec = widget.endSpin.value()
                full_length = widget.music_length
                if abs(end_sec - full_length) < 0.1:
                    trimmed_music_files.append(widget.music_path)
                else:
                    temp_dir = get_temp_dir()
                    trimmed_file = os.path.join(temp_dir, f"trimmed_music_{i}.m4a")
                    cmd_trim = [
                        "ffmpeg", "-y",
                        "-ss", str(start_sec),
                        "-to", str(end_sec),
                        "-i", widget.music_path,
                        "-ac", "2",
                        "-ar", "44100",
                        "-c:a", "aac",
                        trimmed_file
                    ]
                    run_ffmpeg(cmd_trim, "裁切背景音樂")
                    trimmed_music_files.append(trimmed_file)
        
        ratio = "16:9" if self.radio_16_9.isChecked() else "4:3"
        resolution_str = self.combo_resolution.currentText()
        resolution_map = {
            "16:9": {"480P": "854x480", "720P": "1280x720", "1080P": "1920x1080", "2K": "2560x1444", "4K": "3840x2160"},
            "4:3": {"480P": "640x480", "720P": "960x720", "1080P": "1440x1080", "2K": "2048x1536", "4K": "2560x1920"}
        }
        target_resolution = resolution_map[ratio][resolution_str]
        width, height = target_resolution.split('x')
        
        output_path = os.path.join(os.getcwd(), "output_video.mp4")
        temp_dir = get_temp_dir()
        if os.path.exists(output_path):
            try:
                os.remove(output_path)
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "錯誤", f"無法覆蓋舊的輸出檔，請先關閉正在播放的影片。\n\n{e}")
                return
        progress_dialog = QtWidgets.QProgressDialog("影片匯出中...", "取消", 0, 100, self)
        progress_dialog.setWindowTitle("匯出進度")
        progress_dialog.setWindowModality(QtCore.Qt.WindowModal)
        progress_dialog.show()
        QtWidgets.QApplication.processEvents()
        
        segment_files = []
        total_steps = len(image_items) + 3
        current_step = 0
        
        for idx, (file_path, duration, audio_file, is_video, subtitle_text) in enumerate(image_items):
            seg_file = os.path.join(temp_dir, f"segment_{idx}.mp4")
            segment_files.append(seg_file)
            filter_chain = build_video_filter(
                width,
                height,
                self.checkbox_subtitle.isChecked(),
                subtitle_text,
                subtitle_color,
                self.combobox_fontsize.currentText()
            )
            if is_video:
                # 影片若沒有音訊軌，補上靜音音軌，讓後續轉場/acrossfade 不會失敗。
                if media_has_audio(file_path):
                    cmd = [
                        "ffmpeg", "-y",
                        "-i", file_path,
                        "-map", "0:v:0",
                        "-map", "0:a:0",
                        "-vf", filter_chain,
                        "-c:v", "libx264",
                        "-c:a", "aac",
                        "-ac", "2",
                        "-ar", "44100",
                        "-r", "30",
                        "-pix_fmt", "yuv420p",
                        "-t", str(duration),
                        "-shortest",
                        seg_file
                    ]
                else:
                    cmd = [
                        "ffmpeg", "-y",
                        "-i", file_path,
                        "-f", "lavfi",
                        "-t", str(duration),
                        "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                        "-map", "0:v:0",
                        "-map", "1:a:0",
                        "-vf", filter_chain,
                        "-c:v", "libx264",
                        "-c:a", "aac",
                        "-ac", "2",
                        "-ar", "44100",
                        "-r", "30",
                        "-pix_fmt", "yuv420p",
                        "-t", str(duration),
                        "-shortest",
                        seg_file
                    ]
            else:
                if audio_file:
                    cmd = [
                        "ffmpeg", "-y",
                        "-loop", "1",
                        "-t", str(duration),
                        "-i", file_path,
                        "-i", audio_file,
                        "-filter_complex", f"[0:v]{filter_chain}[v];[1:a]apad,atrim=0:{duration},aresample=44100[a]",
                        "-map", "[v]",
                        "-map", "[a]",
                        "-c:v", "libx264",
                        "-c:a", "aac",
                        "-ac", "2",
                        "-ar", "44100",
                        "-r", "30",
                        "-pix_fmt", "yuv420p",
                        "-t", str(duration),
                        seg_file
                    ]
                else:
                    # 沒有音訊的圖片也會加入字幕
                    cmd = [
                        "ffmpeg", "-y",
                        "-loop", "1",
                        "-t", str(duration),
                        "-i", file_path,
                        "-f", "lavfi",
                        "-t", str(duration),
                        "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                        "-vf", filter_chain,
                        "-c:v", "libx264",
                        "-c:a", "aac",
                        "-ac", "2",
                        "-ar", "44100",
                        "-r", "30",
                        "-pix_fmt", "yuv420p",
                        "-shortest",
                        seg_file
                    ]
            run_ffmpeg(cmd, f"建立第 {idx + 1} 段影片")
            current_step += 1
            progress_dialog.setValue(int(current_step / total_steps * 100))
            QtWidgets.QApplication.processEvents()
            if progress_dialog.wasCanceled():
                QtWidgets.QMessageBox.warning(self, "取消", "影片匯出已取消。")
                return
        
        if self.combo_transition.currentText() != "無轉場" and len(segment_files) > 1:
            transition_video = os.path.join(temp_dir, "transition_video.mp4")
            cmd = ["ffmpeg", "-y"]
            for seg in segment_files:
                cmd.extend(["-i", seg])
            filter_complex = ""
            for i in range(len(image_items)):
                filter_complex += f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS,fps=30,format=yuv420p[v{i}];"
                filter_complex += f"[{i}:a]asetpts=PTS-STARTPTS[a{i}];"
            current_v = "v0"
            current_a = "a0"
            current_offset = float(image_items[0][1])
            # 更新轉場對應字典，移除「閃爍切換」
            transition_mapping = {
                "重疊混合轉場": "fade",
                "向左滑入轉場": "slideleft",
                "擦除左側轉場": "wipeleft",
                "圓形展開轉場": "circleopen",
                "像素化轉場": "pixelize",
                "黑色淡出": "fadeblack",
                "白色淡出": "fadewhite",
                "向上滑入": "slideup",
                "向下滑入": "slidedown",
                "擦除右側": "wiperight"
            }
            transition_effect = transition_mapping.get(self.combo_transition.currentText(), "fade")
            for i in range(1, len(segment_files)):
                offset_xfade = current_offset - 1
                out_v = f"vout{i}"
                out_a = f"aout{i}"
                filter_complex += f"[{current_v}][v{i}]xfade=transition={transition_effect}:duration=1:offset={offset_xfade}[{out_v}];"
                filter_complex += f"[{current_a}][a{i}]acrossfade=d=1[cross{i}];"
                current_v = out_v
                current_a = f"cross{i}"
                current_offset += float(image_items[i][1]) - 1
            cmd.extend(["-filter_complex", filter_complex, "-map", f"[{current_v}]", "-map", f"[{current_a}]", "-c:v", "libx264", "-c:a", "aac", "-shortest", transition_video])
            run_ffmpeg(cmd, "合成轉場影片")
            concat_video = transition_video
        else:
            concat_video = os.path.join(temp_dir, "combined_video.mp4")
            segments_txt = os.path.join(temp_dir, "segments.txt")
            with open(segments_txt, "w", encoding="utf-8") as f:
                for seg in segment_files:
                    f.write(concat_file_line(seg))
            cmd_concat = [
                "ffmpeg", "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", segments_txt,
                "-c", "copy",
                concat_video
            ]
            run_ffmpeg(cmd_concat, "串接所有影片片段")
            os.remove(segments_txt)
        current_step += 1
        progress_dialog.setValue(int(current_step / total_steps * 100))
        QtWidgets.QApplication.processEvents()
        if progress_dialog.wasCanceled():
            QtWidgets.QMessageBox.warning(self, "取消", "影片匯出已取消。")
            return
        
        combined_audio = None
        if trimmed_music_files:
            if len(trimmed_music_files) == 1:
                combined_audio = trimmed_music_files[0]
            else:
                audio_list_txt = os.path.join(temp_dir, "audio_list.txt")
                with open(audio_list_txt, "w", encoding="utf-8") as f:
                    for a in trimmed_music_files:
                        f.write(concat_file_line(a))
                combined_audio = os.path.join(temp_dir, "combined_audio.m4a")
                cmd_audio = [
                    "ffmpeg", "-y",
                    "-f", "concat",
                    "-safe", "0",
                    "-i", audio_list_txt,
                    "-ac", "2",
                    "-ar", "44100",
                    "-c:a", "aac",
                    combined_audio
                ]
                run_ffmpeg(cmd_audio, "合併背景音樂")
                os.remove(audio_list_txt)
        current_step += 1
        progress_dialog.setValue(int(current_step / total_steps * 100))
        QtWidgets.QApplication.processEvents()
        if progress_dialog.wasCanceled():
            QtWidgets.QMessageBox.warning(self, "取消", "影片匯出已取消。")
            return
        
        music_volume = self.volumeSlider.value() / 100.0
        if combined_audio:
            cmd_merge = [
                "ffmpeg", "-y",
                "-i", concat_video,
                "-stream_loop", "-1",
                "-i", combined_audio,
                "-filter_complex", f"[1:a]volume={music_volume}[bgm];[0:a][bgm]amix=inputs=2:duration=shortest",
                "-c:v", "copy",
                "-c:a", "aac",
                "-shortest",
                output_path
            ]
        else:
            cmd_merge = [
                "ffmpeg", "-y",
                "-i", concat_video,
                "-c", "copy",
                output_path
            ]
        run_ffmpeg(cmd_merge, "輸出最終影片")
        current_step += 1
        progress_dialog.setValue(int(current_step / total_steps * 100))
        QtWidgets.QApplication.processEvents()
        
        progress_dialog.close()
        
        if os.path.exists(output_path):
            try:
                shutil.rmtree(temp_dir)
            except Exception as e:
                print("刪除 temp 資料夾時發生錯誤:", e)
        else:
            print("最終合成檔案未生成，保留 temp 資料夾以便偵錯。")
        
        msg = (f"影片已輸出至：{output_path}\n\n"
               f"圖片/影片順序及持續時間：\n" +
               "\n".join([f"{os.path.basename(p)[:15]}：{d}秒" for p, d, _, _, _ in image_items]) +
               (f"\n\n背景音樂：\n" + "\n".join([os.path.basename(a) for a in trimmed_music_files]) if trimmed_music_files else "\n\n(無背景音樂)")
               + f"\n\n輸出比例：{ratio}\n解析度：{target_resolution}\n總影片時長：{total_duration} 秒")
        
        showScrollableMessage("匯出完成", msg, self)
    
    def saveProject(self):
        fd = QtWidgets.QFileDialog(self, "另存新檔", "", "Project Files (*.json)")
        fd.setAcceptMode(QtWidgets.QFileDialog.AcceptSave)
        if fd.exec_():
            filePath = fd.selectedFiles()[0]
            project = {}
            images = []
            for i in range(self.imageListWidget.count()):
                widget = self.imageListWidget.itemWidget(self.imageListWidget.item(i))
                if widget:
                    images.append({
                        "file_path": widget.file_path,
                        "duration": widget.duration,
                        "image_audio_path": widget.image_audio_path,
                        "base_duration": widget.base_duration,
                        "manual_subtitle": widget.subtitle_edit.text()
                    })
            project["images"] = images
            music = []
            for i in range(self.musicListWidget.count()):
                widget = self.musicListWidget.itemWidget(self.musicListWidget.item(i))
                if widget:
                    music.append({
                        "music_path": widget.music_path,
                        "start": widget.startSpin.value(),
                        "end": widget.endSpin.value()
                    })
            project["music"] = music
            settings = {
                "ratio": "16:9" if self.radio_16_9.isChecked() else "4:3",
                "resolution": self.combo_resolution.currentText(),
                "volume": self.volumeSlider.value(),
                "transition": self.combo_transition.currentText()
            }
            project["settings"] = settings
            try:
                with open(filePath, "w", encoding="utf-8") as f:
                    json.dump(project, f, ensure_ascii=False, indent=4)
                QtWidgets.QMessageBox.information(self, "存檔完成", f"專案已儲存至 {filePath}")
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "存檔錯誤", str(e))
    
    def openProject(self):
        fd = QtWidgets.QFileDialog(self, "開啟舊檔", "", "Project Files (*.json)")
        fd.setFileMode(QtWidgets.QFileDialog.ExistingFile)
        if fd.exec_():
            filePath = fd.selectedFiles()[0]
            try:
                with open(filePath, "r", encoding="utf-8") as f:
                    project = json.load(f)
                self.imageListWidget.clear()
                self.musicListWidget.clear()
                for img in project.get("images", []):
                    item = QtWidgets.QListWidgetItem()
                    widget = ImageItemWidget(img["file_path"], default_duration=img.get("base_duration", img["duration"]), mainwindow=self)
                    widget.duration = img["duration"]
                    widget.base_duration = img.get("base_duration", img["duration"])
                    if img.get("image_audio_path"):
                        widget.image_audio_path = img["image_audio_path"]
                        widget.spinBox.setValue(img["duration"])
                        widget.audio_label.setText(os.path.basename(img["image_audio_path"]))
                        widget.btn_upload_audio.setText("❌ ")
                        widget.spinBox.setDisabled(True)
                    else:
                        widget.subtitle_edit.setText(img.get("manual_subtitle", ""))
                    # 連接刪除按鈕的信號
                    widget.removeRequested.connect(lambda w=widget: self.removeImageItem(w))
                    item.setSizeHint(widget.sizeHint())
                    self.imageListWidget.addItem(item)
                    self.imageListWidget.setItemWidget(item, widget)
                for m in project.get("music", []):
                    item = QtWidgets.QListWidgetItem()
                    widget = MusicItemWidget(m["music_path"])
                    widget.startSpin.setValue(m.get("start", 0))
                    widget.endSpin.setValue(m.get("end", widget.total_seconds))
                    widget.removeRequested.connect(lambda w=widget: self.removeMusicItem(w))
                    item.setSizeHint(widget.sizeHint())
                    self.musicListWidget.addItem(item)
                    self.musicListWidget.setItemWidget(item, widget)
                settings = project.get("settings", {})
                if settings.get("ratio", "16:9") == "16:9":
                    self.radio_16_9.setChecked(True)
                else:
                    self.radio_4_3.setChecked(True)
                self.combo_resolution.setCurrentText(settings.get("resolution", "480P"))
                self.volumeSlider.setValue(settings.get("volume", 100))
                self.combo_transition.setCurrentText(settings.get("transition", "無轉場"))
                self.updateGlobalSettings()
                self.updateImageSeq()
                QtWidgets.QMessageBox.information(self, "開檔完成", f"專案已載入 {filePath}")
            except Exception as e:
                QtWidgets.QMessageBox.warning(self, "開檔錯誤", str(e))
    
    def newProject(self):
        self.imageListWidget.clear()
        self.musicListWidget.clear()
        self.allDurationSpinBox.setValue(7)
        self.volumeSlider.setValue(100)
        self.volumeSpinBox.setValue(100)
        self.radio_16_9.setChecked(True)
        self.combo_resolution.setCurrentText("480P")
        self.combo_transition.setCurrentText("無轉場")
    
import ctypes

def show_unhandled_error(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return
    message = str(exc_value) or exc_type.__name__
    QtWidgets.QMessageBox.critical(None, "程式錯誤", message)
    sys.__excepthook__(exc_type, exc_value, exc_traceback)

def main():
    # 告訴系統此程式有獨立的 App ID，以利工具列分組及圖示顯示
    myappid = 'mycompany.myproduct.subproduct.version' # 隨意字串
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except Exception:
        pass
    
    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    icon_path = get_resource_path("ico.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QtGui.QIcon(icon_path))
    sys.excepthook = show_unhandled_error
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())

if __name__ == '__main__':
    main()
