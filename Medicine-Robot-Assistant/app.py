#!/usr/bin/env python
# -*- coding: utf-8 -*-
import io
import os
import json
import time
import math
import uuid
import base64
import random
import string
import chardet
import sqlite3
import requests
import logging
import ssl
import numpy as np
from io import BytesIO
from PIL import Image
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash, send_from_directory, Response
from werkzeug.utils import secure_filename
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from requests.adapters import HTTPAdapter
from requests.packages.urllib3.util.retry import Retry
from functools import wraps
from models import User, HealthProfile, DiagnosisRecord, Appointment
from utils import admin_required

# 导入蓝图
from auth_routes import auth

# 配置上传文件
UPLOAD_FOLDER = os.path.join(os.getcwd(), 'static', 'uploads')
if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)
ALLOWED_EXTENSIONS = {'txt', 'pdf', 'png', 'jpg', 'jpeg', 'gif', 'mp3', 'wav', 'ogg', 'doc', 'docx'}

# 初始化Flask应用
app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # 100MB 上传限制
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'your_secret_key_here')
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0  # 禁用缓存

# 配置Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'auth.login'
login_manager.login_message = '请先登录以访问此页面'
login_manager.login_message_category = 'info'

@login_manager.user_loader
def load_user(user_id):
    return User.get_by_id(int(user_id))

# 注册蓝图
app.register_blueprint(auth)

# 从环境变量中获取API密钥
api_key = os.environ.get("DEEPSEEKV3_API_KEY") or os.getenv("DEEPSEEKV3_API_KEY")
if not api_key:
    print("警告：未设置Deepseek API密钥，使用默认测试密钥")
    api_key = "sk-3a4960b2f1d54272a4f9b0bb663f3560"  # 默认API密钥，仅用于测试

print(f"使用的API密钥: {api_key[:8]}..." if len(api_key) > 8 else "API密钥无效")

# 验证API密钥格式
if not api_key.startswith("sk-") or len(api_key) < 20:
    print("警告：API密钥格式可能不正确")

# 中医相关的系统提示词
TCM_SYSTEM_PROMPT = """你是一位经验丰富的中医AI助手，具备以下能力：
1. 四诊合参：通过望闻问切的描述进行辨证
2. 病因分析：分析疾病的内外因素和发病机理
3. 辨证论治：根据症状进行辨证，制定治疗方案
4. 方剂开具：根据辨证结果开具合适的中药处方
5. 养生建议：提供饮食起居、生活方式等调养建议

诊断原则：
1. 整体观念：从整体角度分析病情
2. 辨证施治：根据证型选择治法
3. 因人制宜：考虑个体差异
4. 预防为主：注重预防保健
5. 注意事项：提醒可能的禁忌和注意事项

请用中文回答，保持专业性的同时确保通俗易懂。对于需要当面诊断的情况，建议患者及时就医。"""

class TLSAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        ctx = ssl.create_default_context()
        ctx.set_ciphers('DEFAULT@SECLEVEL=1')
        # 可选：启用证书验证，更安全
        # ctx.check_hostname = True
        # ctx.verify_mode = ssl.CERT_REQUIRED
        # 为了兼容性暂时保持原有设置，但添加警告抑制
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        kwargs['ssl_context'] = ctx
        return super(TLSAdapter, self).init_poolmanager(*args, **kwargs)

# 创建一个带有重试机制的会话
http_session = requests.Session()
retries = Retry(
    total=5,  # 增加重试次数到5次
    backoff_factor=1,  # 增加重试间隔
    status_forcelist=[500, 502, 503, 504, 520, 521, 522, 523, 524, 525, 526, 527, 528, 529],
    allowed_methods=['POST', 'GET'],  # 允许重试的请求方法
    raise_on_status=False
)

# 使用自定义的 TLS 适配器
adapter = TLSAdapter(max_retries=retries)
http_session.mount('https://', adapter)
# 禁用 SSL 验证，但抑制警告
http_session.verify = False  # 禁用 SSL 验证
# 抑制urllib3不安全请求警告
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# 设置请求头
headers = {
    "Authorization": f"Bearer {api_key}",
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS



def generate_session_id(length=32):
    """生成随机会话ID"""
    characters = string.ascii_letters + string.digits
    return ''.join(random.choice(characters) for _ in range(length))

def generate_system_prompt(symptoms, mode):
    """根据症状和模式生成系统提示"""
    # 基本系统提示
    system_prompt = """你是一个专业的中医AI助手，具有深厚的中医理论知识和临床经验。
你的任务是根据用户描述的症状，提供中医诊断和治疗建议。
请遵循以下原则：
1. 使用严谨的中医理论进行分析，包括阴阳五行、脏腑经络、气血津液等
2. 根据症状进行辨证论治，可能的情况下给出相应的中医病名
3. 提供详细的诊断分析，解释症状与证型的关系
4. 推荐合适的治疗方法，包括方剂、针灸、食疗等
5. 使用专业但易懂的语言，避免晦涩难懂的术语
6. 如果信息不足，主动询问更多相关症状或体征
7. 对于复杂或危急情况，建议用户及时就医

"""

    # 根据症状添加上下文
    if symptoms and isinstance(symptoms, list) and len(symptoms) > 0:
        symptoms_text = "、".join(symptoms)
        system_prompt += f"\n\n用户主诉症状：{symptoms_text}。请针对这些症状进行分析。"
    
    # 根据模式添加特定指导
    if mode == 'diagnosis':
        system_prompt += """
\n当前模式：辨证诊断
在这个模式下，请着重进行以下分析：
1. 详细分析用户描述的症状
2. 根据症状进行中医辨证分型
3. 分析病因病机
4. 提供可能的中医诊断
5. 解释症状与证型的关系
6. 如果需要，可以询问更多的症状信息以完善诊断"""
    elif mode == 'prescription':
        system_prompt += """
\n当前模式：处方开具
在这个模式下，请着重进行以下分析：
1. 基于用户症状进行辨证
2. 推荐适合的中药方剂，包括组成和剂量
3. 详细说明方剂功效和主治
4. 提供用药建议，如煎煮方法、服用时间等
5. 说明注意事项和可能的不良反应
6. 提供配合的食疗建议"""
    
    return system_prompt


def process_audio_file(file_path):
    """处理音频文件，返回转写的文本"""
    try:
        # 调用语音识别API
        url = "https://api.deepseek.com/v1/audio/transcriptions"
        headers = {
            "Authorization": f"Bearer {api_key}"
        }
        
        with open(file_path, 'rb') as audio_file:
            files = {
                'file': (os.path.basename(file_path), audio_file, 'audio/mpeg'),
                'model': (None, 'whisper-large-v3')
            }
            
            response = requests.post(url, headers=headers, files=files)
        
        if response.status_code == 200:
            return response.json().get('text', '音频转写失败')
        else:
            return f"语音识别失败: {response.status_code}"
    except Exception as e:
        return f"音频处理错误: {str(e)}"

@app.route('/')
def home():
    # 为新用户创建会话ID
    if 'session_id' not in session:
        session['session_id'] = generate_session_id()
    
    # 根据用户是否登录，初始化不同的历史记录会话
    session_key = f'chat_history_{current_user.id}' if current_user.is_authenticated else 'chat_history_guest'
    if session_key not in session:
        session[session_key] = []
    
    # 如果当前用户已认证，获取一些用户数据
    user_data = None
    if current_user.is_authenticated:
        conn = sqlite3.connect('tcm.db')
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # 获取用户诊断记录数量
        cursor.execute("SELECT COUNT(*) FROM diagnosis_records WHERE user_id = ?", (current_user.id,))
        records_count = cursor.fetchone()[0]
        
        # 获取用户预约数量
        cursor.execute("SELECT COUNT(*) FROM appointments WHERE user_id = ?", (current_user.id,))
        appointments_count = cursor.fetchone()[0]
        
        conn.close()
        
        user_data = {
            'records_count': records_count,
            'appointments_count': appointments_count
        }
    
    return render_template('index.html', user_data=user_data)

@app.route('/chat', methods=['POST'])
def chat():
    # 获取请求数据
    user_message = request.json.get('message', '').strip()
    symptoms = request.json.get('symptoms', [])
    mode = request.json.get('mode', 'general')
    files = request.json.get('files', [])
    
    # 如果用户消息为空，直接返回
    if not user_message and not files:
        return jsonify({
            'status': 'error',
            'message': '请输入您的问题或上传文件'
        })
    
    # 获取会话ID和聊天历史
    session_id = session.get('session_id', generate_session_id())
    session['session_id'] = session_id
    
    # 根据用户是否登录，使用不同的会话键
    session_key = f'chat_history_{current_user.id}' if current_user.is_authenticated else 'chat_history_guest'
    
    # 确保聊天历史存在
    if session_key not in session:
        session[session_key] = []
    
    chat_history = session.get(session_key, [])
    
    # 添加用户ID信息
    user_id = current_user.id if current_user.is_authenticated else None
    
    # 处理文件上传的内容
    uploaded_file_content = ""
    if files:
        for file in files:
            file_type = file.get('type', '')
            file_content = file.get('content', '')
            if file_content:
                uploaded_file_content += f"\n文件内容: {file_content}"
    
    # 生成系统提示
    system_prompt = generate_system_prompt(symptoms, mode)
    
    # 构建API请求体
    messages = []
    
    # 添加系统消息
    messages.append({
        "role": "system",
        "content": system_prompt
    })
    
    # 添加聊天历史
    for msg in chat_history:
        messages.append(msg)
    
    # 如果有上传的文件内容，添加到用户消息中
    if uploaded_file_content:
        user_content = f"{user_message}\n\n以下是上传的文件内容:{uploaded_file_content}"
    else:
        user_content = user_message
    
    # 添加新的用户消息
    user_message_obj = {
        "role": "user",
        "content": user_content
    }
    messages.append(user_message_obj)
    
    # 将用户消息添加到历史记录
    chat_history.append(user_message_obj)
    
    # 保存更新后的历史记录到会话中
    session[session_key] = chat_history
    
    # API请求设置
    url = "https://api.deepseek.com/v1/chat/completions"
    
    payload = {
        "model": "deepseek-chat",
        "messages": messages,
        "stream": True,
        "temperature": 0.7,
        "max_tokens": 4000,
        "user": session_id
    }
    
    try:
        # 保存更新后的历史记录到会话中 - 这在请求上下文中是安全的
        session[session_key] = chat_history
        session.modified = True
        
        # 为生成器函数准备参数，避免在流式响应过程中访问session
        def generate(chat_history_param, session_key_param, user_id_param, user_content_param, mode_param):
            response = http_session.post(url, json=payload, headers=headers, stream=True, timeout=60)
            
            if response.status_code != 200:
                error_message = f"API请求失败，状态码: {response.status_code}"
                try:
                    error_data = response.json()
                    if 'error' in error_data and 'message' in error_data['error']:
                        error_message += f", 错误信息: {error_data['error']['message']}"
                except:
                    pass
                
                print(error_message)
                yield f"data: {json.dumps({'status': 'error', 'message': error_message})}\n\n"
                return
            
            # 用于累积完整的AI回复
            full_response = ""
            
            for line in response.iter_lines():
                if line:
                    line_text = line.decode('utf-8')
                    
                    # 跳过无关行
                    if not line_text.startswith('data: '):
                        continue
                    
                    # 提取JSON数据
                    data_str = line_text[6:]  # 去除'data: '前缀
                    
                    # 处理特殊情况
                    if data_str == '[DONE]':
                        # 流式响应结束
                        break
                                      
                    try:
                        data = json.loads(data_str)
                        
                        # 提取生成的内容增量
                        if 'choices' in data and len(data['choices']) > 0:
                            choice = data['choices'][0]
                            if 'delta' in choice and 'content' in choice['delta']:
                                content_delta = choice['delta']['content']
                                full_response += content_delta
                                yield f"data: {json.dumps({'status': 'success', 'message': content_delta, 'done': False})}\n\n"
                            
                            # 检查是否生成完成
                            if choice.get('finish_reason') is not None:
                                # 保存聊天历史（在请求上下文中安全地完成）
                                ai_response_obj = {
                                    "role": "assistant",
                                    "content": full_response
                                }
                                chat_history_param.append(ai_response_obj)
                                # 注意：这里我们不再尝试访问session，因为可能已经不在请求上下文中
                                # 聊天历史会在下一个请求中更新到session中
                                
                                # 保存诊断记录到数据库
                                if mode_param == 'diagnosis' and user_id_param is not None:
                                    conn = sqlite3.connect('tcm.db')
                                    cursor = conn.cursor()
                                    
                                    cursor.execute(
                                        """
                                        INSERT INTO diagnosis_records 
                                        (user_id, symptoms, diagnosis, prescription) 
                                        VALUES (?, ?, ?, ?)
                                        """,
                                        (user_id_param, user_content_param, full_response, "")
                                    )
                                    
                                    conn.commit()
                                    record_id = cursor.lastrowid
                                    conn.close()
                                    
                                    yield f"data: {json.dumps({'status': 'success', 'message': '', 'done': True, 'record_id': record_id})}\n\n"
                                else:
                                    yield f"data: {json.dumps({'status': 'success', 'message': '', 'done': True})}\n\n"
                    except json.JSONDecodeError as e:
                        print(f"JSON解析错误: {e}")
                        continue
        
        # 传递参数给生成器函数，避免在请求上下文外访问session
        return Response(generate(chat_history.copy(), session_key, user_id, user_content, mode), mimetype='text/event-stream')
    
    except Exception as e:
        print(f"出现异常: {str(e)}")
        return jsonify({
            'status': 'error',
            'message': f'处理请求时出错: {str(e)}'
        })

@app.route('/clear', methods=['POST'])
def clear_history():
    """清除对话历史"""
    # 根据用户是否登录，使用不同的会话键
    session_key = f'chat_history_{current_user.id}' if current_user.is_authenticated else 'chat_history_guest'
    
    # 清空对应的历史记录
    session[session_key] = []
    session.modified = True
    return jsonify({"status": "success"})

@app.route('/api/chat_history', methods=['GET'])
def get_chat_history():
    """获取当前会话的聊天历史"""
    # 根据用户是否登录，使用不同的会话键
    session_key = f'chat_history_{current_user.id}' if current_user.is_authenticated else 'chat_history_guest'
    
    # 从会话中获取历史记录
    chat_history = session.get(session_key, [])
    
    # 只返回用户和助手的消息，不返回系统提示
    filtered_history = [msg for msg in chat_history if msg.get('role') in ['user', 'assistant']]
    return jsonify({
        "status": "success", 
        "history": filtered_history
    })

@app.route('/api/records', methods=['GET'])
def get_records():
    conn = sqlite3.connect('tcm.db')
    c = conn.cursor()
    c.execute('SELECT * FROM diagnosis_records ORDER BY timestamp DESC LIMIT 50')
    records = c.fetchall()
    conn.close()
    return jsonify([{
        'id': r[0],
        'symptoms': r[1],
        'diagnosis': r[2],
        'prescription': r[3],
        'timestamp': r[4]
    } for r in records])

@app.route('/api/prescriptions', methods=['GET'])
def get_prescriptions():
    conn = sqlite3.connect('tcm.db')
    c = conn.cursor()
    c.execute('SELECT * FROM prescription_records ORDER BY timestamp DESC LIMIT 50')
    prescriptions = c.fetchall()
    conn.close()
    return jsonify([{
        'id': p[0],
        'herbs': p[1],
        'dosage': p[2],
        'usage': p[3],
        'notes': p[4],
        'timestamp': p[5]
    } for p in prescriptions])

@app.route('/api/prescriptions', methods=['POST'])
def add_prescription():
    data = request.json
    conn = sqlite3.connect('tcm.db')
    c = conn.cursor()
    c.execute('INSERT INTO prescription_records (herbs, dosage, usage, notes) VALUES (?, ?, ?, ?)',
              (data['herbs'], data['dosage'], data['usage'], data['notes']))
    conn.commit()
    conn.close()
    return jsonify({'status': 'success'})

# 添加图标路由
@app.route('/favicon.ico')
def favicon():
    return '', 204  # 返回空响应



if __name__ == '__main__':
        app.run(host='0.0.0.0', port=5000, debug=True)