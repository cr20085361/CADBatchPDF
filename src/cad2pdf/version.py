"""唯一版本源：窗口标题、关于对话框、打包脚本与离线安装包均必须引用此处常量。"""

APP_NAME = "CADBatchPDF"
APP_VERSION = "1.1.0"
APP_DISPLAY = f"{APP_NAME} {APP_VERSION}"
APP_SUBTITLE = "结构工程 CAD 极速批量转矢量 PDF 工具"
APP_PUBLISHER = "CADBatchPDF Engineering Tools"
APP_GUID = "{8B64F2C1-4D9A-4E7B-9C52-3A71E8F04D12}"
INSTALLER_BASENAME = f"{APP_NAME}-Setup-{APP_VERSION}"

GITHUB_OWNER = "cr20085361"
GITHUB_REPO = "CADBatchPDF"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"
GITHUB_RELEASES_URL = f"{GITHUB_REPO_URL}/releases"
GITHUB_RELEASES_API = (
    f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
)
