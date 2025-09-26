from flask import Blueprint, render_template, redirect, url_for, flash, request, session
from flask_login import login_user, logout_user, login_required, current_user
from models import User, HealthProfile
from werkzeug.security import check_password_hash, generate_password_hash
import sqlite3
import random
import string

auth = Blueprint('auth', __name__, url_prefix='/auth')

@auth.route('/login', methods=['GET', 'POST'])
def login():
    """"""
    # 重定向到首页
    if current_user.is_authenticated:
        return redirect(url_for('home'))
    
    form = LoginForm()
    if form.validate_on_submit():
        try:
            user = User.get_by_username(form.username.data)
            if user and user.verify_password(form.password.data):
                login_user(user)
                user.update_last_login()
                flash('登录成功', 'success')
                next_page = request.args.get('next')
                return redirect(next_page if next_page else url_for('home'))
            flash('用户名或密码错误', 'danger')
        except Exception as e:
            print(f"登录过程中出错: {str(e)}")
            flash(f'登录过程中出错，请联系管理员', 'danger')
    
    return render_template('login.html', form=form)

def get_db_connection():
    conn = sqlite3.connect('tcm.db')
    conn.row_factory = sqlite3.Row
    return conn

def generate_session_id(length=32):
    """生成随机会话ID"""
    chars = string.ascii_letters + string.digits
    return ''.join(random.choice(chars) for _ in range(length)) 