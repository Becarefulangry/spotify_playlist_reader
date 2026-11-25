#!/usr/bin/env python3
"""
Прогресс-бар и секундомер для длительных операций
"""
import sys
import time
from datetime import datetime

class Timer:
    """Секундомер для замера времени выполнения"""
    def __init__(self):
        self.start_time = None
        self.end_time = None
    
    def start(self):
        """Запускает секундомер"""
        self.start_time = time.time()
        self.end_time = None
        return self
    
    def stop(self):
        """Останавливает секундомер"""
        self.end_time = time.time()
        return self
    
    def elapsed(self):
        """Возвращает прошедшее время в секундах"""
        if self.start_time is None:
            return 0
        end = self.end_time if self.end_time else time.time()
        return end - self.start_time
    
    def format_time(self, seconds):
        """Форматирует время в человекочитаемый формат"""
        if seconds < 60:
            return f"{seconds:.1f}с"
        elif seconds < 3600:
            minutes = int(seconds // 60)
            secs = int(seconds % 60)
            return f"{minutes}м {secs}с"
        else:
            hours = int(seconds // 3600)
            minutes = int((seconds % 3600) // 60)
            return f"{hours}ч {minutes}м"
    
    def __str__(self):
        return self.format_time(self.elapsed())

class ProgressBar:
    def __init__(self, total, prefix='', suffix='', length=50, fill='█', empty='░'):
        """
        Args:
            total (int): Общее количество шагов
            prefix (str): Текст перед прогресс-баром
            suffix (str): Текст после прогресс-бара
            length (int): Длина прогресс-бара в символах
            fill (str): Символ заполнения
            empty (str): Символ пустого места
        """
        self.total = total
        self.prefix = prefix
        self.suffix = suffix
        self.length = length
        self.fill = fill
        self.empty = empty
        self.current = 0
        self.start_time = datetime.now()
        self.last_update = 0
        self.timer = Timer().start()
        
    def update(self, current=None, suffix=None):
        """Обновляет прогресс-бар"""
        if current is not None:
            self.current = min(current, self.total)
        else:
            self.current += 1
        
        if suffix is not None:
            self.suffix = suffix
        
        # Обновляем не чаще чем 10 раз в секунду
        now = time.time()
        if now - self.last_update < 0.1 and self.current < self.total:
            return
        
        self.last_update = now
        
        # Вычисляем прогресс
        percent = self.current / self.total
        filled_length = int(self.length * percent)
        
        bar = self.fill * filled_length + self.empty * (self.length - filled_length)
        
        # Время выполнения
        elapsed = self.timer.elapsed()
        elapsed_str = self.timer.format_time(elapsed)
        
        # Оценка оставшегося времени
        if self.current > 0:
            remaining = (elapsed / self.current) * (self.total - self.current)
            remaining_str = self.timer.format_time(remaining)
        else:
            remaining_str = '???'
        
        # Формируем строку
        line = f'\r{self.prefix} |{bar}| {percent:>6.1%} [{self.current}/{self.total}] {elapsed_str}<{remaining_str} {self.suffix}'
        
        sys.stdout.write(line)
        sys.stdout.flush()
    
    def finish(self, message=''):
        """Завершает прогресс-бар"""
        elapsed = self.timer.elapsed()
        elapsed_str = self.timer.format_time(elapsed)
        if message:
            print(f'\r{message} ({elapsed_str})')
        else:
            print(f'\r✅ Готово! ({elapsed_str})')

class Spinner:
    """Спиннер с секундомером для операций без известной длительности"""
    
    def __init__(self, message='Загрузка...'):
        self.message = message
        self.frames = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']
        self.current = 0
        self.running = False
        self.timer = None
    
    def start(self):
        """Запускает спиннер с секундомером"""
        self.running = True
        self.timer = Timer().start()
        self._spin()
    
    def _spin(self):
        """Один шаг спиннера"""
        if not self.running:
            return
        
        frame = self.frames[self.current % len(self.frames)]
        elapsed = self.timer.elapsed()
        elapsed_str = self.timer.format_time(elapsed)
        
        sys.stdout.write(f'\r{frame} {self.message} [{elapsed_str}]')
        sys.stdout.flush()
        self.current += 1
        
        # Планируем следующий шаг
        import threading
        threading.Timer(0.1, self._spin).start()
    
    def stop(self, final_message='✅ Готово!'):
        """Останавливает спиннер и показывает итоговое время"""
        self.running = False
        elapsed = self.timer.elapsed()
        elapsed_str = self.timer.format_time(elapsed)
        sys.stdout.write(f'\r{final_message} ({elapsed_str})\n')
        sys.stdout.flush()