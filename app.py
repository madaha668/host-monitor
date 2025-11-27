from flask import Flask, render_template, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
import subprocess
import platform
import socket
import re
import threading
import time
import os

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///database/hosts.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# Database Models
class Host(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    hostname = db.Column(db.String(255), nullable=False)
    ip_address = db.Column(db.String(45), nullable=False, unique=True)
    os_type = db.Column(db.String(50))
    is_alive = db.Column(db.Boolean, default=False)
    last_check = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'hostname': self.hostname,
            'ip_address': self.ip_address,
            'os_type': self.os_type,
            'is_alive': self.is_alive,
            'last_check': self.last_check.isoformat() if self.last_check else None,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class HostStatus(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    host_id = db.Column(db.Integer, db.ForeignKey('host.id'), nullable=False)
    status = db.Column(db.Boolean, nullable=False)  # True = up, False = down
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    uptime_seconds = db.Column(db.Integer, default=0)
    
    host = db.relationship('Host', backref=db.backref('status_history', lazy=True))

class HostDetail(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    host_id = db.Column(db.Integer, db.ForeignKey('host.id'), nullable=False, unique=True)
    cpu_info = db.Column(db.Text)
    memory_total = db.Column(db.String(50))
    memory_used = db.Column(db.String(50))
    disk_info = db.Column(db.Text)
    platform_info = db.Column(db.Text)
    last_updated = db.Column(db.DateTime, default=datetime.utcnow)
    
    host = db.relationship('Host', backref=db.backref('details', uselist=False))

# Initialize database
with app.app_context():
    db.create_all()

def ping_host(ip_address):
    """Check if host is alive using ping"""
    param = '-n' if platform.system().lower() == 'windows' else '-c'
    command = ['ping', param, '1', '-W', '1', ip_address]
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=2)
        return result.returncode == 0
    except:
        return False

def detect_os(ip_address):
    """Detect OS type based on TTL and other methods"""
    param = '-n' if platform.system().lower() == 'windows' else '-c'
    command = ['ping', param, '1', ip_address]
    
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=2, text=True)
        output = result.stdout + result.stderr
        
        # TTL-based detection
        ttl_match = re.search(r'ttl=(\d+)', output, re.IGNORECASE)
        if ttl_match:
            ttl = int(ttl_match.group(1))
            if ttl <= 64:
                return 'linux'
            elif ttl <= 128:
                return 'windows'
            elif ttl <= 255:
                return 'macos'
        
        # Try to get hostname for additional clues
        try:
            hostname = socket.gethostbyaddr(ip_address)[0].lower()
            if 'win' in hostname or 'pc' in hostname:
                return 'windows'
            elif 'mac' in hostname or 'osx' in hostname:
                return 'macos'
            elif 'linux' in hostname or 'ubuntu' in hostname or 'debian' in hostname:
                return 'linux'
        except:
            pass
            
    except:
        pass
    
    return 'unknown'

def get_hostname(ip_address):
    """Get hostname from IP address"""
    try:
        hostname = socket.gethostbyaddr(ip_address)[0]
        return hostname
    except:
        return ip_address

def calculate_uptime(host_id):
    """Calculate current uptime for a host"""
    with app.app_context():
        # Get the last status change to 'up'
        last_up = HostStatus.query.filter_by(
            host_id=host_id,
            status=True
        ).order_by(HostStatus.timestamp.desc()).first()
        
        if last_up:
            # Check if there's a 'down' status after the last 'up'
            last_down = HostStatus.query.filter_by(
                host_id=host_id,
                status=False
            ).filter(HostStatus.timestamp > last_up.timestamp).first()
            
            if not last_down:
                # Still up, calculate uptime from last_up to now
                uptime = (datetime.utcnow() - last_up.timestamp).total_seconds()
                return int(uptime)
    
    return 0

def monitor_hosts():
    """Background task to monitor all hosts"""
    while True:
        with app.app_context():
            hosts = Host.query.all()
            for host in hosts:
                is_alive = ping_host(host.ip_address)
                previous_status = host.is_alive
                
                # Update host status
                host.is_alive = is_alive
                host.last_check = datetime.utcnow()
                
                # Record status change
                if previous_status != is_alive:
                    uptime = 0
                    if previous_status and not is_alive:
                        # Host went down, calculate final uptime
                        uptime = calculate_uptime(host.id)
                    
                    status_record = HostStatus(
                        host_id=host.id,
                        status=is_alive,
                        uptime_seconds=uptime
                    )
                    db.session.add(status_record)
                
                # Detect OS if unknown
                if not host.os_type or host.os_type == 'unknown':
                    if is_alive:
                        host.os_type = detect_os(host.ip_address)
                
                db.session.commit()
        
        time.sleep(10)  # Check every 10 seconds

# Start monitoring thread
monitor_thread = threading.Thread(target=monitor_hosts, daemon=True)
monitor_thread.start()

# Routes
@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/hosts', methods=['GET'])
def get_hosts():
    hosts = Host.query.all()
    result = []
    for host in hosts:
        host_dict = host.to_dict()
        if host.is_alive:
            host_dict['uptime'] = calculate_uptime(host.id)
        else:
            host_dict['uptime'] = 0
        result.append(host_dict)
    return jsonify(result)

@app.route('/api/hosts', methods=['POST'])
def add_host():
    data = request.json
    ip_address = data.get('ip_address')
    
    if not ip_address:
        return jsonify({'error': 'IP address is required'}), 400
    
    # Check if host already exists
    existing = Host.query.filter_by(ip_address=ip_address).first()
    if existing:
        return jsonify({'error': 'Host already exists'}), 400
    
    # Get hostname
    hostname = get_hostname(ip_address)
    
    # Create new host
    host = Host(
        hostname=hostname,
        ip_address=ip_address,
        os_type='unknown'
    )
    
    db.session.add(host)
    db.session.commit()
    
    # Immediately check the host
    is_alive = ping_host(ip_address)
    host.is_alive = is_alive
    host.last_check = datetime.utcnow()
    
    if is_alive:
        host.os_type = detect_os(ip_address)
        # Record initial status
        status_record = HostStatus(host_id=host.id, status=True)
        db.session.add(status_record)
    
    db.session.commit()
    
    return jsonify(host.to_dict()), 201

@app.route('/api/hosts/<int:host_id>', methods=['DELETE'])
def delete_host(host_id):
    host = Host.query.get(host_id)
    if not host:
        return jsonify({'error': 'Host not found'}), 404
    
    # Delete related records
    HostStatus.query.filter_by(host_id=host_id).delete()
    HostDetail.query.filter_by(host_id=host_id).delete()
    
    db.session.delete(host)
    db.session.commit()
    
    return jsonify({'message': 'Host deleted'}), 200

@app.route('/api/hosts/<int:host_id>/history', methods=['GET'])
def get_host_history(host_id):
    hours = request.args.get('hours', 24, type=int)
    since = datetime.utcnow() - timedelta(hours=hours)
    
    history = HostStatus.query.filter(
        HostStatus.host_id == host_id,
        HostStatus.timestamp >= since
    ).order_by(HostStatus.timestamp.asc()).all()
    
    result = [{
        'timestamp': record.timestamp.isoformat(),
        'status': record.status,
        'uptime_seconds': record.uptime_seconds
    } for record in history]
    
    return jsonify(result)

@app.route('/api/hosts/<int:host_id>/details', methods=['GET'])
def get_host_details(host_id):
    host = Host.query.get(host_id)
    if not host:
        return jsonify({'error': 'Host not found'}), 404
    
    details = HostDetail.query.filter_by(host_id=host_id).first()
    
    result = {
        'host': host.to_dict(),
        'details': {
            'cpu_info': details.cpu_info if details else 'N/A',
            'memory_total': details.memory_total if details else 'N/A',
            'memory_used': details.memory_used if details else 'N/A',
            'disk_info': details.disk_info if details else 'N/A',
            'platform_info': details.platform_info if details else 'N/A',
            'last_updated': details.last_updated.isoformat() if details else None
        }
    }
    
    return jsonify(result)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
