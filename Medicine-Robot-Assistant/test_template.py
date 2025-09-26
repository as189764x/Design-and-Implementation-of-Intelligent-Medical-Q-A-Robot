#!/usr/bin/env python
# -*- coding: utf-8 -*-

from flask import Flask, render_template, Blueprint, redirect, url_for, flash, request
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length

app = Flask(__name__)
app.config['SECRET_KEY'] = 'testkey123'


# 创建认证蓝图
auth = Blueprint('auth', __name__, url_prefix='/auth')

# 注册蓝图
app.register_blueprint(auth)

@app.route('/')
def home():
    """首页"""
    return "欢迎来到首页!"

@app.route('/test')
def test():
    """测试路由"""
    return "测试成功!"

if __name__ == '__main__':
    app.run(debug=True, port=5001) 