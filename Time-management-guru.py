#!/usr/bin/env python
# -*- coding: utf-8 -*-

import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont

from core import APP_NAME, ORG_NAME
from ui import ModernWindow

def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    
    # 强制在 Windows 下使用较好的字体渲染
    font = QFont("Microsoft YaHei", 10)
    app.setFont(font)
    
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    
    window = ModernWindow()
    window.show()
    
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
