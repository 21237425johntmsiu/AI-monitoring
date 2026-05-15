#!/usr/bin/env python3
"""
GRK 测试脚本 - 模拟离线设备发送邮件
用于测试邮件发送功能（不真实查询 API）
"""

from datetime import datetime, timedelta
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# SMTP 配置
SMTP_CONFIG = {
    "host": "smtpdm-ap-southeast-1.aliyun.com",
    "port": 80,
    "username": "siutatmin02388882@ant-intl.com",
    "password": "Gjfhhgghh1!",
    "from_email": "siutatmin02388882@ant-intl.com"
}

# 测试收件人
TEST_RECIPIENT = "siutatmin02388882@ant-intl.com"
CC_LIST = [
    "zkc01983872@ant-intl.com",
    "hxy01116563@ant-intl.com",
    "waikit.chan@ant-intl.com"
]


def format_alert_html(alert_devices, cutoff_time):
    """格式化 HTML 邮件内容 - 支持颜色和高亮"""
    
    lines = []
    lines.append('<html><body>')
    lines.append('<p><strong>Dear SC,</strong></p>')
    cut_time_str = cutoff_time.strftime('%H:%M')
    lines.append(f'<p>We noticed below GRK is <span style="color:#c00;font-weight:bold;">OFFLINE</span> (cut-off time {cut_time_str}):</p>')
    lines.append('<ol style="margin-left:0; padding-left:0;">')
    
    for idx, d in enumerate(alert_devices, 1):
        emails = d['emails'][0] if isinstance(d['emails'], list) and len(d['emails']) > 0 else str(d['emails'])
        
        line = f'<li>{idx}.{d["station_chinese"]} station Gate({d["gate_id"]}) [Station Email: {emails}] [Offline Date & time:{d["update_time"]}]'
        
        hours_offline = d.get('hours_offline', 0)
        
        if hours_offline > 2:
            if hours_offline >= 24:
                days = int(hours_offline // 24)
                suffix = f' <span style="font-weight:bold;color:#c00;">over {days} day{"s" if days > 1 else ""}</span>'
            else:
                hours = int(hours_offline)
                suffix = f' <span style="font-weight:bold;color:#c00;">over {hours} hours</span>'
            
            line += suffix
        
        line += '</li>'
        lines.append(line)
    
    lines.append('</ol>')
    lines.append('<p><br></p>')
    lines.append('<p># Please try(Power off -> wait 1min after monitor dark -> power on) for the Gate or report fault to SBM/Maintenance Contractor via RailASSURE System for call SBM handling / investigation</p>')
    lines.append('<p>If any problems please contact our hotline 2187 8603</p>')
    lines.append('<p><br></p>')
    lines.append('<p>Regards,<br>AlipayHK Helpdesk</p>')
    lines.append('</body></html>')
    
    return ''.join(lines)

def send_test_email():
    """发送测试邮件"""
    
    print("="*70)
    print("📧 GRK 离线告警测试邮件")
    print("="*70)
    print()
    
    # 获取当前时间
    now = datetime.now()
    current_hour = now.hour if now.hour % 2 == 0 else now.hour - 1
    cutoff_time = now.replace(hour=current_hour, minute=0, second=0, microsecond=0)
    
    # 构建邮件主题和正文
    subject = "[Please action] AFC GRK offline > 2 hours at below stations"
    html_content = format_alert_html(ALERT_DEVICES, cutoff_time)
    
    # 创建邮件
    msg = MIMEMultipart('alternative')
    msg['Subject'] = subject
    msg['From'] = SMTP_CONFIG['from_email']
    msg['To'] = TEST_RECIPIENT
    
    # Add all CC recipients from list
    if CC_LIST and len(CC_LIST) > 1:
        msg['Cc'] = ', '.join(CC_LIST[1:])
    elif CC_LIST:
        msg['Cc'] = CC_LIST[0]
    
    # Attach both plain and HTML versions
    text_part = MIMEText("See HTML version for formatted alert.", 'plain', 'utf-8')
    msg.attach(text_part)
    
    html_part = MIMEText(html_content, 'html', 'utf-8')
    msg.attach(html_part)
    
    # 打印预览
    print("📨 邮件预览:")
    print("-"*70)
    print(f"主题：{subject}")
    print(f"收件人：{TEST_RECIPIENT}")
    print(f"抄送：{', '.join(CC_LIST)}")
    print("-"*70)
    print()
    print("HTML 正文预览:")
    print("<html>")
    for line in format_alert_html(ALERT_DEVICES, cutoff_time).split('\n'):
        clean_line = line.replace('<br>', '<break>').replace('</p>', '</break>').replace('<li>', '* ').replace('</li>', '')
        if clean_line.strip():
            print(clean_line.replace('<break>', '').replace('</break>', ''))
    print("</html>")
    print("-"*70)
    print()
    
    # 发送邮件
    print("🚀 正在发送邮件...")
    try:
        with smtplib.SMTP(SMTP_CONFIG['host'], SMTP_CONFIG['port'], timeout=30) as server:
            server.starttls()
            server.login(SMTP_CONFIG['username'], SMTP_CONFIG['password'])
            server.send_message(msg)
        
        print()
        print("✅ 测试邮件已成功发送!")
        print()
        print("请检查以下邮箱:")
        print(f"  • To:   {TEST_RECIPIENT}")
        print(f"  • CC:   {', '.join(CC_LIST)}")
        print()
        print("="*70)
        
        return True
        
    except Exception as e:
        print(f"\n❌ 邮件发送失败: {str(e)}")
        return False

if __name__ == "__main__":
    success = send_test_email()
    exit(0 if success else 1)
