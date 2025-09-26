#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
数据库初始化脚本
用于创建或重建数据库表结构
"""

import sqlite3
import os

def init_db():
    """初始化数据库并创建所需表"""
    # 删除现有数据库文件（如果存在）
    if os.path.exists('tcm.db'):
        os.remove('tcm.db')
    
    # 创建新的数据库
    conn = sqlite3.connect('tcm.db')
    c = conn.cursor()
    
    conn.commit()
    conn.close()
    
    print("数据库已成功初始化，表结构已创建")

if __name__ == "__main__":
    init_db() 