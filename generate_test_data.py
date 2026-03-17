"""
生成测试日志数据脚本
用于生成 10万+ 条日志数据用于压力测试
"""
import json
import random
from datetime import datetime, timedelta
from pathlib import Path


def generate_log_entry(timestamp: datetime, index: int) -> dict:
    """生成单条日志条目"""
    levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
    level_weights = [0.4, 0.4, 0.12, 0.07, 0.01]  # 权重分布
    
    sources = [
        'auth-service', 'order-service', 'payment-service',
        'inventory-service', 'notification-service', 'api-gateway',
        'cache-service', 'db-pool', 'scheduler', 'system-monitor'
    ]
    
    messages = {
        'DEBUG': [
            'Cache hit ratio={ratio}',
            'Database query executed in {duration}ms',
            'Request processed successfully',
            'Connection pool status: active={active}, idle={idle}'
        ],
        'INFO': [
            'User {user_id} logged in from {ip}',
            'Order {order_id} created successfully',
            'Payment processed: transaction_id={txn_id}',
            'Scheduled task {task_name} completed',
            'Service {service} started on port {port}'
        ],
        'WARNING': [
            'Slow query detected: duration={duration}s',
            'Memory usage at {usage}%',
            'API rate limit approaching: {percent}%',
            'Connection pool exhausted, waiting...'
        ],
        'ERROR': [
            'Database connection timeout after {timeout}s',
            'Failed to process request: {error}',
            'NullPointerException at {class_name}:{line}',
            'Payment failed for order {order_id}: {reason}'
        ],
        'CRITICAL': [
            'System shutdown initiated: {reason}',
            'Out of memory error',
            'Database corruption detected',
            'Security breach detected from {ip}'
        ]
    }
    
    level = random.choices(levels, weights=level_weights)[0]
    source = random.choice(sources)
    message_template = random.choice(messages[level])
    
    # 填充模板
    message = message_template.format(
        ratio=round(random.uniform(0.7, 0.99), 2),
        duration=random.randint(1, 5000) if 'duration' in message_template else random.uniform(0.1, 10.0),
        user_id=random.randint(10000, 99999),
        ip=f"192.168.{random.randint(0, 255)}.{random.randint(1, 254)}",
        order_id=f"ORD-{datetime.now().year}-{random.randint(1000, 9999)}",
        txn_id=f"TXN-{random.randint(100000, 999999)}",
        task_name=random.choice(['cleanup', 'backup', 'sync', 'report']),
        service=source,
        port=random.randint(8000, 9000),
        usage=random.randint(80, 98),
        percent=random.randint(85, 99),
        timeout=random.randint(5, 30),
        error=random.choice(['Connection refused', 'Timeout', 'Invalid input', 'Resource not found']),
        class_name=random.choice(['OrderService', 'UserController', 'PaymentGateway']),
        line=random.randint(1, 500),
        reason=random.choice(['memory_exhausted', 'disk_full', 'manual_shutdown'])
    )
    
    entry = {
        "timestamp": timestamp.isoformat() + "Z",
        "level": level,
        "message": message,
        "source": source,
        "trace_id": f"trace-{random.randint(100000, 999999)}",
        "span_id": f"span-{random.randint(1000, 9999)}"
    }
    
    # 添加额外字段
    if level in ['ERROR', 'CRITICAL']:
        entry['exception'] = random.choice([
            'java.lang.NullPointerException',
            'java.sql.SQLException',
            'java.net.SocketTimeoutException'
        ])
    
    if source == 'auth-service':
        entry['user_id'] = str(random.randint(10000, 99999))
    
    return entry


def generate_logs(count: int = 100000, output_file: str = 'sample_logs/large_sample.json'):
    """生成日志文件"""
    output_path = Path(output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    print(f"正在生成 {count:,} 条日志数据...")
    
    base_time = datetime(2024, 1, 15, 8, 0, 0)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        for i in range(count):
            # 时间递增，模拟真实场景
            offset_seconds = i * random.uniform(0.1, 2.0)
            timestamp = base_time + timedelta(seconds=offset_seconds)
            
            entry = generate_log_entry(timestamp, i)
            f.write(json.dumps(entry, ensure_ascii=False) + '\n')
            
            if (i + 1) % 10000 == 0:
                print(f"  已生成 {(i + 1):,} 条...")
    
    print(f"✓ 日志数据已保存到: {output_path}")
    print(f"  文件大小: {output_path.stat().st_size / 1024 / 1024:.2f} MB")


if __name__ == '__main__':
    import argparse
    
    parser = argparse.ArgumentParser(description='生成测试日志数据')
    parser.add_argument('--count', '-c', type=int, default=100000,
                       help='生成的日志条数 (默认: 100000)')
    parser.add_argument('--output', '-o', default='sample_logs/large_sample.json',
                       help='输出文件路径')
    
    args = parser.parse_args()
    
    generate_logs(args.count, args.output)
