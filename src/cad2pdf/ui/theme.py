"""高对比度浅色工业工程风 PyQt6 样式表。"""

APP_QSS = """
QMainWindow, QDialog {
    background-color: #F4F6F9;
    color: #1E293B;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

QFrame#HeaderBar {
    background-color: #FFFFFF;
    border-bottom: 1px solid #E2E8F0;
}

QLabel#AppTitleLabel {
    font-size: 17px;
    font-weight: 700;
    color: #0F172A;
}

QLabel#AppSubtitleLabel {
    font-size: 12px;
    color: #64748B;
}

QLabel#EngineBadge {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #BFDBFE;
    border-radius: 11px;
    padding: 3px 10px;
    font-size: 12px;
    font-weight: 600;
}

QFrame#CardFrame {
    background-color: #FFFFFF;
    border: 1px solid #DCE3EC;
    border-radius: 10px;
}

QFrame#DropZone {
    background-color: #F8FAFC;
    border: 2px dashed #93C5FD;
    border-radius: 10px;
}

QFrame#DropZone:hover {
    background-color: #EFF6FF;
    border-color: #2563EB;
}

QLabel#SectionTitle {
    font-size: 13px;
    font-weight: 700;
    color: #0F172A;
    padding-top: 2px;
}

QLabel#HintLabel {
    font-size: 12px;
    color: #64748B;
}

QPushButton {
    background-color: #FFFFFF;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #F1F5F9;
    border-color: #94A3B8;
}

QPushButton:pressed {
    background-color: #E2E8F0;
}

QPushButton:disabled {
    color: #94A3B8;
    background-color: #F8FAFC;
    border-color: #E2E8F0;
}

QPushButton#PrimaryButton {
    background-color: #1D4ED8;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 11px 18px;
    font-size: 14px;
    font-weight: 700;
}

QPushButton#PrimaryButton:hover {
    background-color: #1E40AF;
}

QPushButton#PrimaryButton:disabled {
    background-color: #93C5FD;
    color: #FFFFFF;
}

QPushButton#DangerButton {
    background-color: #DC2626;
    color: #FFFFFF;
    border: none;
    border-radius: 8px;
    padding: 11px 18px;
    font-size: 14px;
    font-weight: 700;
}

QPushButton#DangerButton:hover {
    background-color: #B91C1C;
}

QPushButton#SuccessButton {
    background-color: #059669;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton#SuccessButton:hover {
    background-color: #047857;
}

QTableWidget {
    background-color: #FFFFFF;
    alternate-background-color: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    gridline-color: #EEF2F6;
    selection-background-color: #DBEAFE;
    selection-color: #0F172A;
}

QHeaderView::section {
    background-color: #F8FAFC;
    color: #475569;
    border: none;
    border-bottom: 1px solid #DCE3EC;
    border-right: 1px solid #EEF2F6;
    padding: 7px 8px;
    font-weight: 600;
    font-size: 12px;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 5px 8px;
    min-height: 20px;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border-color: #2563EB;
}

QCheckBox, QRadioButton {
    spacing: 6px;
    color: #1E293B;
}

QProgressBar {
    border: 1px solid #DCE3EC;
    border-radius: 6px;
    background-color: #E2E8F0;
    text-align: center;
    height: 18px;
    font-size: 11px;
    font-weight: 600;
    color: #0F172A;
}

QProgressBar::chunk {
    background-color: #2563EB;
    border-radius: 5px;
}
"""
