import folder_paths
from .core.minio_handler import MinioHandler
from .core.utils import (
    logger,
    validate_file_path,
    validate_expires_hours,
    validate_compression_quality,
    validate_video_crf,
    validate_file_size,
    validate_image_dimensions,
    MAX_FILE_SIZE_GENERAL
)

import os
import json
import uuid
import torch
import datetime
import numpy as np
from PIL import Image
from io import BytesIO
# Type hints используются в docstrings и для будущих улучшений

minio_config = "minio_config.json"

def clean_minio_host(host):
    """Удаляет протокол из хоста Minio (http:// или https://)"""
    if not host:
        return host
    host = host.strip()
    # Удаляем протоколы
    for protocol in ['http://', 'https://']:
        if host.startswith(protocol):
            host = host[len(protocol):]
            break
    return host

def Load_minio_config():
    folder = folder_paths.output_directory
    minio_config_path = os.path.join(folder, minio_config)
    if os.path.exists(minio_config_path):
        with open(minio_config_path, 'r') as file:
            config_data = json.load(file)
        save_config_to_env(config_data)
        return config_data
    else:
        config_data = {
            "MINIO_HOST": os.environ.get("MINIO_HOST"),
            "MINIO_PORT": os.environ.get("MINIO_PORT"),
            "MINIO_ENDPOINT": os.environ.get("MINIO_ENDPOINT"),
            "MINIO_ACCESS_KEY": os.environ.get("MINIO_ACCESS_KEY"),
            "MINIO_SECRET_KEY": os.environ.get("MINIO_SECRET_KEY"),
            "COMFYINPUT_BUCKET": os.environ.get("COMFYINPUT_BUCKET"),
            "COMFYOUTPUT_BUCKET": os.environ.get("COMFYOUTPUT_BUCKET"),
            "MINIO_SECURE": os.environ.get("MINIO_SECURE"),
        }

        if all(value is not None for value in config_data.values()):
            save_config_to_local(config_data)
            return config_data
        else:
            return None

def save_config_to_env(config_data):
    if config_data:
        os.environ["MINIO_HOST"] = config_data["MINIO_HOST"]
        os.environ["MINIO_PORT"] = config_data["MINIO_PORT"]
        os.environ["MINIO_ENDPOINT"] = config_data["MINIO_ENDPOINT"]
        os.environ["MINIO_ACCESS_KEY"] = config_data["MINIO_ACCESS_KEY"]
        os.environ["MINIO_SECRET_KEY"] = config_data["MINIO_SECRET_KEY"]
        os.environ["COMFYINPUT_BUCKET"] = config_data["COMFYINPUT_BUCKET"]
        os.environ["COMFYOUTPUT_BUCKET"] = config_data["COMFYOUTPUT_BUCKET"]
        os.environ["MINIO_SECURE"] = str(config_data["MINIO_SECURE"])

def save_config_to_local(config_data): 
    if config_data:
        folder = folder_paths.output_directory
        minio_config_path = os.path.join(folder, minio_config)
        with open(minio_config_path, "w") as config_file:
            json.dump(config_data, config_file, indent=4)

def get_config_data(config):
    """
    Получает конфигурацию MinIO из ноды или файла.
    
    Args:
        config: Конфигурация из ноды SetMinioConfig или None
        
    Returns:
        Словарь с конфигурацией
        
    Raises:
        Exception: Если конфигурация не найдена
    """
    if isinstance(config, dict) and "data" in config:
        return config["data"]
    else:
        config_data = Load_minio_config()
        if config_data is None:
            raise Exception("Please configure Minio first using SetMinioConfig node")
        return config_data

class SetMinioConfig:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "minio_host": (
                    "STRING",
                    {
                        "default": "host.docker.internal",
                        "multiline": False,
                        "tooltip": "Хост Minio. Используйте host.docker.internal для доступа к хосту из Docker контейнера"
                    },
                ),
                "minio_port": (
                    "STRING",
                    {
                        "default": "9000",
                    },
                ),
                "minio_access_key": (
                    "STRING",
                    {
                        "default": "",
                    },
                ),
                "minio_secret_key": (
                    "STRING",
                    {
                        "default": "",
                    },
                ),
                "ComfyUI_input_bucket": (
                    "STRING",
                    {
                        "default": "comfyinput",
                    },
                ),
                "ComfyUI_output_bucket": (
                    "STRING",
                    {
                        "default": "comfyoutput",
                    },
                ),
                "minio_secure": ("BOOLEAN", {"default": False}),
            },
        }

    CATEGORY = "ComfyUI-API-Tools"
    FUNCTION = "main"
    RETURN_TYPES = ('JSON',)
    RETURN_NAMES = ('config',)

    def main(
        self,
        minio_host,
        minio_port,
        minio_access_key,
        minio_secret_key,
        ComfyUI_input_bucket,
        ComfyUI_output_bucket,
        minio_secure
    ):

        # Очищаем хост от протокола, если он указан
        cleaned_host = clean_minio_host(minio_host)
        
        # Проверяем порт: для API должен использоваться порт 9002, а не 9003 (веб-интерфейс)
        if minio_port == "9003":
            logger.warning("[SetMinioConfig] ВНИМАНИЕ: Порт 9003 - это порт веб-интерфейса. Для API нужно использовать порт 9002!")
            logger.info("[SetMinioConfig] Автоматически изменяю порт с 9003 на 9002")
            minio_port = "9002"
        
        os.environ["MINIO_HOST"] = cleaned_host
        os.environ["MINIO_PORT"] = minio_port
        os.environ["MINIO_ENDPOINT"] = f"{cleaned_host}:{minio_port}"
        os.environ["MINIO_ACCESS_KEY"] = minio_access_key
        os.environ["MINIO_SECRET_KEY"] = minio_secret_key
        os.environ["COMFYINPUT_BUCKET"] = ComfyUI_input_bucket
        os.environ["COMFYOUTPUT_BUCKET"] = ComfyUI_output_bucket
        os.environ["MINIO_SECURE"] = str(minio_secure)
        
        try:
            # Сбрасываем singleton, чтобы применить новую конфигурацию
            MinioHandler.reset_instance()
            minio_client = MinioHandler.get_instance()
        except Exception as e:
            error_msg = f"Ошибка инициализации Minio клиента: {str(e)}"
            logger.error(f"[SetMinioConfig] {error_msg}", exc_info=True)
            text = error_msg
            status = 1
            config_data = {
                "MINIO_HOST": cleaned_host,
                "MINIO_PORT": minio_port,
                "MINIO_ENDPOINT": f"{cleaned_host}:{minio_port}",
                "MINIO_ACCESS_KEY": minio_access_key,
                "MINIO_SECRET_KEY": minio_secret_key,
                "COMFYINPUT_BUCKET": ComfyUI_input_bucket,
                "COMFYOUTPUT_BUCKET": ComfyUI_output_bucket,
                "MINIO_SECURE": minio_secure,
            }
            save_config_to_local(config_data)
            response = {
                "status": status, 
                "message": text, 
                "data": config_data
            }
            return (response,)
        
        text = ''
        status = 1
        if minio_client.is_minio_connected(ComfyUI_input_bucket):
            status = 0
            text = "Minio initialize successful!"
        else:
            error_detail = minio_client.get_last_error() or "Неизвестная ошибка"
            text = f"Minio unable to connect: {error_detail}. Please check if your Minio is configured correctly!"
            logger.error(f"[SetMinioConfig] {text}")

        cleaned_host = clean_minio_host(minio_host)
        # Используем исправленный порт для сохранения конфигурации
        config_data = {
            "MINIO_HOST": cleaned_host,
            "MINIO_PORT": minio_port,
            "MINIO_ENDPOINT": f"{cleaned_host}:{minio_port}",
            "MINIO_ACCESS_KEY": minio_access_key,
            "MINIO_SECRET_KEY": minio_secret_key,
            "COMFYINPUT_BUCKET": ComfyUI_input_bucket,
            "COMFYOUTPUT_BUCKET": ComfyUI_output_bucket,
            "MINIO_SECURE": minio_secure,
        }
        save_config_to_local(config_data)
        
        response = {
            "status": status, 
            "message": text, 
            "data": config_data
        }
        
        return (response,)

class SaveImageToMinio:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "config": ("JSON",),
                "images": ("IMAGE",),
                "bucket_type": (
                    ["input", "output"],
                    {"default": "output"},
                ),
                "filename_prefix": (
                    "STRING",
                    {
                        "default": "ComfyUI",
                    },
                ),
                "expires_hours": (
                    "INT",
                    {"default": 1, "min": 1, "max": 168, "step": 1, "tooltip": "Время жизни URL в часах (1-168)"},
                ),
                "enable_compression": ("BOOLEAN", {"default": False}),
                "compression_quality": (
                    "INT",
                    {"default": 85, "min": 1, "max": 100, "step": 1},
                ),
                "image_format": (
                    ["png", "jpg", "webp"],
                    {"default": "png"},
                ),
            },
        }

    CATEGORY = "ComfyUI-API-Tools"
    FUNCTION = "main"
    RETURN_TYPES = ("JSON", "STRING")
    RETURN_NAMES = ("result", "file_path")

    def main(self, config, images, bucket_type, filename_prefix, expires_hours, 
             enable_compression, compression_quality, image_format):
        
        # Получаем конфигурацию
        config_data = get_config_data(config)
        
        # Определяем bucket
        if bucket_type == 'input':
            bucket_name = config_data["COMFYINPUT_BUCKET"]
        else:
            bucket_name = config_data["COMFYOUTPUT_BUCKET"]

        # Валидация входных данных
        expires_hours = validate_expires_hours(expires_hours)
        compression_quality = validate_compression_quality(compression_quality)
        
        try:
            # Используем singleton для переиспользования клиента
            minio_client = MinioHandler.get_instance()
        except Exception as e:
            error_msg = f"Ошибка инициализации Minio клиента: {str(e)}"
            logger.error(f"[SaveImageToMinio] {error_msg}", exc_info=True)
            raise Exception(error_msg)
        
        if not minio_client.is_minio_connected(bucket_name):
            error_detail = minio_client.get_last_error() or "Неизвестная ошибка подключения"
            error_msg = f"Failed to connect to Minio: {error_detail}"
            logger.error(f"[SaveImageToMinio] {error_msg}")
            raise Exception(error_msg)

        results = []
        errors = []
        
        for idx, image_item in enumerate(images):
            # Генерируем имя файла
            timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            unique_id = str(uuid.uuid4())[:8]
            file_name = f"{filename_prefix}_{timestamp}_{unique_id}.{image_format}"
            
            try:
                # Конвертируем данные в numpy array
                if isinstance(image_item, torch.Tensor):
                    image_array = image_item.cpu().numpy()
                else:
                    image_array = image_item
                
                # Конвертируем в формат для изображения
                if image_array.dtype != np.uint8:
                    image_array = (image_array * 255).astype(np.uint8)
                
                # Проверяем размеры изображения
                validate_image_dimensions(image_array)
                
                if enable_compression:
                    file_stream = minio_client.compress_image(
                        image_array, 
                        format=image_format, 
                        quality=compression_quality
                    )
                else:
                    # Простое сохранение без сжатия
                    image = Image.fromarray(image_array)
                    file_stream = BytesIO()
                    image.save(file_stream, format=image_format.upper())
                    file_stream.seek(0)
                
                # Загружаем в Minio
                minio_client.put_media_by_stream(
                    bucket_name=bucket_name,
                    file_name=file_name,
                    file_stream=file_stream,
                    media_type="image"
                )
                
                # Получаем URL
                url = minio_client.get_file_url_by_name(
                    bucket_name=bucket_name,
                    file_name=file_name,
                    expires_hours=expires_hours,
                )
                
                result = {
                    "filename": file_name,
                    "media_type": "image",
                    "bucket_name": bucket_name,
                    "url": url,
                    "compression_enabled": enable_compression,
                    "file_size": file_stream.getbuffer().nbytes if hasattr(file_stream, 'getbuffer') else 0
                }
                results.append(result)
                
            except Exception as e:
                error_msg = f"Ошибка обработки изображения {idx + 1}: {str(e)}"
                logger.error(f"[SaveImageToMinio] {error_msg}", exc_info=True)
                errors.append({
                    "index": idx,
                    "error": error_msg
                })
        
        # Проверяем, что хотя бы одно изображение обработано
        if not results:
            error_details = "; ".join([e["error"] for e in errors]) if errors else "Неизвестная ошибка"
            raise Exception(f"Не удалось обработать ни одно изображение. Ошибки: {error_details}")
        
        # Предупреждаем, если были частичные ошибки
        if errors:
            logger.warning(
                f"[SaveImageToMinio] Обработано {len(results)} из {len(images)} изображений. "
                f"Ошибок: {len(errors)}"
            )
        
        # Возвращаем результаты и первый filename как file_path для совместимости
        file_path = results[0]["filename"] if results else ""
        return (results, file_path)

class SaveVideoToMinio:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "config": ("JSON",),
                "video_frames": ("IMAGE",),
                "bucket_type": (
                    ["input", "output"],
                    {"default": "output"},
                ),
                "filename_prefix": (
                    "STRING",
                    {
                        "default": "ComfyUI",
                    },
                ),
                "expires_hours": (
                    "INT",
                    {"default": 1, "min": 1, "max": 168, "step": 1, "tooltip": "Время жизни URL в часах (1-168)"},
                ),
                "enable_compression": ("BOOLEAN", {"default": False}),
                "video_crf": (
                    "INT",
                    {"default": 23, "min": 0, "max": 51, "step": 1},
                ),
                "fps": (
                    "INT",
                    {"default": 30, "min": 1, "max": 120, "step": 1},
                ),
            },
        }

    CATEGORY = "ComfyUI-API-Tools"
    FUNCTION = "main"
    RETURN_TYPES = ("JSON", "STRING")
    RETURN_NAMES = ("result", "file_path")

    def main(self, config, video_frames, bucket_type, filename_prefix, expires_hours, 
             enable_compression, video_crf, fps):
        
        # Получаем конфигурацию
        config_data = get_config_data(config)
        
        # Определяем bucket
        if bucket_type == 'input':
            bucket_name = config_data["COMFYINPUT_BUCKET"]
        else:
            bucket_name = config_data["COMFYOUTPUT_BUCKET"]

        # Валидация входных данных
        expires_hours = validate_expires_hours(expires_hours)
        video_crf = validate_video_crf(video_crf)
        
        try:
            # Используем singleton для переиспользования клиента
            minio_client = MinioHandler.get_instance()
        except Exception as e:
            error_msg = f"Ошибка инициализации Minio клиента: {str(e)}"
            logger.error(f"[SaveVideoToMinio] {error_msg}", exc_info=True)
            raise Exception(error_msg)
        
        if not minio_client.is_minio_connected(bucket_name):
            error_detail = minio_client.get_last_error() or "Неизвестная ошибка подключения"
            error_msg = f"Failed to connect to Minio: {error_detail}"
            logger.error(f"[SaveVideoToMinio] {error_msg}")
            raise Exception(error_msg)

        # Генерируем имя файла (при отключенном сжатии сохраняем первый кадр как PNG)
        timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        unique_id = str(uuid.uuid4())[:8]
        file_extension = "mp4" if enable_compression else "png"
        stored_media_type = "video" if enable_compression else "image"
        file_name = f"{filename_prefix}_{timestamp}_{unique_id}.{file_extension}"
        
        try:
            # Конвертируем кадры в numpy arrays
            frames = []
            for frame_item in video_frames:
                if isinstance(frame_item, torch.Tensor):
                    frame_array = frame_item.cpu().numpy()
                else:
                    frame_array = frame_item
                frames.append(frame_array)
            
            if enable_compression:
                file_stream = minio_client.compress_video(frames, crf=video_crf, fps=fps)
                if file_stream is None:
                    raise Exception("Не удалось создать сжатое видео. Убедитесь, что FFmpeg установлен.")
            else:
                # Простое сохранение первого кадра как изображения
                frame = frames[0] if frames else video_frames[0]
                if isinstance(frame, torch.Tensor):
                    frame = frame.cpu().numpy()
                if frame.dtype != np.uint8:
                    frame = (frame * 255).astype(np.uint8)
                image = Image.fromarray(frame)
                file_stream = BytesIO()
                image.save(file_stream, format="PNG")
                file_stream.seek(0)
            
            # Загружаем в Minio
            minio_client.put_media_by_stream(
                bucket_name=bucket_name,
                file_name=file_name,
                file_stream=file_stream,
                media_type=stored_media_type
            )
            
            # Получаем URL
            url = minio_client.get_file_url_by_name(
                bucket_name=bucket_name,
                file_name=file_name,
                expires_hours=expires_hours,
            )
            
            result = {
                "filename": file_name,
                "media_type": stored_media_type,
                "bucket_name": bucket_name,
                "url": url,
                "compression_enabled": enable_compression,
                "file_size": file_stream.getbuffer().nbytes if hasattr(file_stream, 'getbuffer') else 0
            }
            
            # Для совместимости со сквозными соединениями возвращаем пустой file_path,
            # так как исходный путь отсутствует (данные приходят как кадры)
            return ([result], "")
            
        except Exception as e:
            raise Exception(f"Error processing video: {e}")

class SaveGifToMinio:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "config": ("JSON",),
                "gif_frames": ("IMAGE",),
                "bucket_type": (
                    ["input", "output"],
                    {"default": "output"},
                ),
                "filename_prefix": (
                    "STRING",
                    {
                        "default": "ComfyUI",
                    },
                ),
                "expires_hours": (
                    "INT",
                    {"default": 1, "min": 1, "max": 168, "step": 1, "tooltip": "Время жизни URL в часах (1-168)"},
                ),
                "enable_compression": ("BOOLEAN", {"default": True}),
                "duration": (
                    "INT",
                    {"default": 100, "min": 10, "max": 1000, "step": 10},
                ),
                "optimize": ("BOOLEAN", {"default": True}),
            },
        }

    CATEGORY = "ComfyUI-API-Tools"
    FUNCTION = "main"
    RETURN_TYPES = ("JSON", "STRING")
    RETURN_NAMES = ("result", "file_path")

    def main(self, config, gif_frames, bucket_type, filename_prefix, expires_hours, 
             enable_compression, duration, optimize):
        
        # Получаем конфигурацию
        config_data = get_config_data(config)
        
        # Определяем bucket
        if bucket_type == 'input':
            bucket_name = config_data["COMFYINPUT_BUCKET"]
        else:
            bucket_name = config_data["COMFYOUTPUT_BUCKET"]

        # Валидация входных данных
        expires_hours = validate_expires_hours(expires_hours)
        
        try:
            # Используем singleton для переиспользования клиента
            minio_client = MinioHandler.get_instance()
        except Exception as e:
            error_msg = f"Ошибка инициализации Minio клиента: {str(e)}"
            logger.error(f"[SaveGifToMinio] {error_msg}", exc_info=True)
            raise Exception(error_msg)
        
        if not minio_client.is_minio_connected(bucket_name):
            error_detail = minio_client.get_last_error() or "Неизвестная ошибка подключения"
            error_msg = f"Failed to connect to Minio: {error_detail}"
            logger.error(f"[SaveGifToMinio] {error_msg}")
            raise Exception(error_msg)

        # Генерируем имя файла (при отключенном сжатии сохраняем первый кадр как PNG)
        timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
        unique_id = str(uuid.uuid4())[:8]
        file_extension = "gif" if enable_compression else "png"
        stored_media_type = "gif" if enable_compression else "image"
        file_name = f"{filename_prefix}_{timestamp}_{unique_id}.{file_extension}"
        
        try:
            # Конвертируем кадры в numpy arrays
            frames = []
            for frame_item in gif_frames:
                if isinstance(frame_item, torch.Tensor):
                    frame_array = frame_item.cpu().numpy()
                else:
                    frame_array = frame_item
                frames.append(frame_array)
            
            if enable_compression:
                file_stream = minio_client.compress_gif(frames, optimize=optimize, duration=duration)
                if file_stream is None:
                    raise Exception("Не удалось создать сжатый GIF")
            else:
                # Простое сохранение первого кадра как изображения
                frame = frames[0] if frames else gif_frames[0]
                if isinstance(frame, torch.Tensor):
                    frame = frame.cpu().numpy()
                if frame.dtype != np.uint8:
                    frame = (frame * 255).astype(np.uint8)
                image = Image.fromarray(frame)
                file_stream = BytesIO()
                image.save(file_stream, format="PNG")
                file_stream.seek(0)
            
            # Загружаем в Minio
            minio_client.put_media_by_stream(
                bucket_name=bucket_name,
                file_name=file_name,
                file_stream=file_stream,
                media_type=stored_media_type
            )
            
            # Получаем URL
            url = minio_client.get_file_url_by_name(
                bucket_name=bucket_name,
                file_name=file_name,
                expires_hours=expires_hours,
            )
            
            result = {
                "filename": file_name,
                "media_type": stored_media_type,
                "bucket_name": bucket_name,
                "url": url,
                "compression_enabled": enable_compression,
                "file_size": file_stream.getbuffer().nbytes if hasattr(file_stream, 'getbuffer') else 0
            }
            
            # Для совместимости со сквозными соединениями возвращаем пустой file_path,
            # так как исходный путь отсутствует (данные приходят как кадры)
            return ([result], "")
            
        except Exception as e:
            raise Exception(f"Error processing GIF: {e}")

class LoadMediaFromMinio:
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "config": ("JSON",),
                "media_type": (
                    ["image", "video", "gif"],
                    {"default": "image"},
                ),
                "bucket_type": (
                    ["input", "output"],
                    {"default": "input"},
                ),
                "filename": ("STRING", {"default": ""}),
            },
        }

    CATEGORY = "ComfyUI-API-Tools"
    FUNCTION = "main"
    RETURN_TYPES = ("IMAGE", "MASK")
    RETURN_NAMES = ("image", "mask")

    def main(self, config, media_type, bucket_type, filename):
        from contextlib import closing
        
        # Получаем конфигурацию
        config_data = get_config_data(config)
        
        # Определяем bucket
        if bucket_type == 'input':
            bucket_name = config_data["COMFYINPUT_BUCKET"]
        else:
            bucket_name = config_data["COMFYOUTPUT_BUCKET"]

        try:
            # Используем singleton для переиспользования клиента
            minio_client = MinioHandler.get_instance()
        except Exception as e:
            error_msg = f"Ошибка инициализации Minio клиента: {str(e)}"
            logger.error(f"[LoadMediaFromMinio] {error_msg}", exc_info=True)
            raise Exception(error_msg)
        
        if not minio_client.is_minio_connected(bucket_name):
            error_detail = minio_client.get_last_error() or "Неизвестная ошибка подключения"
            error_msg = f"Failed to connect to Minio: {error_detail}"
            logger.error(f"[LoadMediaFromMinio] {error_msg}")
            raise Exception(error_msg)

        if not filename:
            raise Exception("Please specify filename")

        try:
            # Загружаем файл из Minio с гарантированным закрытием потока
            with closing(minio_client.get_file_by_name(bucket_name, filename)) as file_stream:
                if media_type == "image":
                    image_array, mask = minio_client.load_image_from_stream(file_stream)
                    image_tensor = torch.from_numpy(image_array)[None,]
                    mask_tensor = torch.from_numpy(mask)
                    return (image_tensor, mask_tensor)
                
                elif media_type == "video":
                    frames = minio_client.load_video_from_stream(file_stream)
                    if frames:
                        # Возвращаем первый кадр как изображение
                        first_frame = torch.from_numpy(frames[0])[None,]
                        # Создаем маску правильного размера
                        h, w = frames[0].shape[:2]
                        mask = torch.zeros((h, w), dtype=torch.float32, device="cpu")
                        return (first_frame, mask)
                    else:
                        raise Exception("No frames found in video")
                
                elif media_type == "gif":
                    frames = minio_client.load_gif_from_stream(file_stream)
                    if frames:
                        # Возвращаем первый кадр как изображение
                        first_frame = torch.from_numpy(frames[0])[None,]
                        # Создаем маску правильного размера
                        h, w = frames[0].shape[:2]
                        mask = torch.zeros((h, w), dtype=torch.float32, device="cpu")
                        return (first_frame, mask)
                    else:
                        raise Exception("No frames found in GIF")
                
                else:
                    raise Exception(f"Unsupported media type: {media_type}")
                
        except Exception as e:
            raise Exception(f"Error loading media: {e}")

class SaveFileToMinio:
    """
    Нода для сохранения файлов в Minio по пути к файлу на диске
    Поддерживает изображения, видео, GIF и другие типы файлов
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "config": ("JSON",),
                "file_path": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "tooltip": "Путь к файлу на диске для сохранения в Minio"
                    },
                ),
                "type": (
                    ["input", "output"],
                    {"default": "output"},
                ),
                "object_name": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "tooltip": "Имя файла в Minio (если пустое, используется оригинальное имя)"
                    },
                ),
                "expires_hours": (
                    "INT",
                    {"default": 1, "min": 1, "max": 168, "step": 1, "tooltip": "Время жизни URL в часах (1-168)"},
                ),
                "add_random_hash": (
                    "BOOLEAN",
                    {"default": True, "tooltip": "Добавлять случайный хэш к имени файла"},
                ),
                "hash_length": (
                    "INT",
                    {"default": 8, "min": 4, "max": 32, "step": 1},
                ),
            },
        }

    CATEGORY = "ComfyUI-API-Tools"
    FUNCTION = "main"
    RETURN_TYPES = ("JSON", "STRING")
    RETURN_NAMES = ("result", "file_path")

    def main(self, config, file_path, type, object_name, expires_hours, add_random_hash, hash_length):
        # Получаем конфигурацию
        config_data = get_config_data(config)
        
        if not file_path.strip():
            raise Exception("Путь к файлу не может быть пустым")
        
        # Валидация пути к файлу (защита от path traversal)
        try:
            file_path = validate_file_path(file_path, allow_absolute=True)
        except ValueError as e:
            logger.error(f"[SaveFileToMinio] Ошибка валидации пути: {e}")
            raise Exception(f"Невалидный путь к файлу: {e}")
        
        # Проверяем существование файла
        if not os.path.exists(file_path):
            raise Exception(f"Файл не найден: {file_path}")
        
        # Проверяем размер файла
        try:
            validate_file_size(file_path, MAX_FILE_SIZE_GENERAL)
        except ValueError as e:
            logger.error(f"[SaveFileToMinio] Ошибка проверки размера файла: {e}")
            raise Exception(str(e))
        
        # Валидация входных данных
        expires_hours = validate_expires_hours(expires_hours)
        
        try:
            # Используем singleton для переиспользования клиента
            minio_client = MinioHandler.get_instance()
        except Exception as e:
            error_msg = f"Ошибка инициализации Minio клиента: {str(e)}"
            logger.error(f"[SaveFileToMinio] {error_msg}", exc_info=True)
            raise Exception(error_msg)
        
        # Определяем bucket
        if type == 'input':
            bucket_name = config_data["COMFYINPUT_BUCKET"]
        else:
            bucket_name = config_data["COMFYOUTPUT_BUCKET"]

        if not minio_client.is_minio_connected(bucket_name):
            error_detail = minio_client.get_last_error() or "Неизвестная ошибка подключения"
            error_msg = f"Failed to connect to Minio: {error_detail}"
            logger.error(f"[SaveFileToMinio] {error_msg}")
            raise Exception(error_msg)
        
        try:
            # Если object_name не указан, используем имя файла
            if not object_name.strip():
                object_name = os.path.basename(file_path)

            # Добавляем случайный хэш к имени
            if add_random_hash:
                base, ext = os.path.splitext(object_name)
                try:
                    random_suffix = uuid.uuid4().hex[:max(1, min(32, int(hash_length)))]
                except Exception:
                    random_suffix = uuid.uuid4().hex[:8]
                object_name = f"{base}-{random_suffix}{ext}"
            
            # Загружаем файл в Minio
            minio_client.put_file_by_path(
                bucket_name=bucket_name,
                file_path=file_path,
                object_name=object_name
            )
            
            # Получаем URL для доступа к файлу
            url = minio_client.get_file_url_by_name(
                bucket_name=bucket_name,
                file_name=object_name,
                expires_hours=expires_hours,
            )
            
            # Получаем информацию о файле
            file_size = os.path.getsize(file_path)
            file_extension = os.path.splitext(file_path)[1].lower()
            
            result = {
                "filename": object_name,
                "original_path": file_path,
                "type": type,
                "bucket_name": bucket_name,
                "url": url,
                "file_size": file_size,
                "file_extension": file_extension,
                "status": "success"
            }
            
            # Возвращаем также сквозной путь, чтобы можно было удалить локальный файл
            return (result, file_path)
            
        except Exception as e:
            error_result = {
                "filename": object_name if object_name.strip() else os.path.basename(file_path),
                "original_path": file_path,
                "type": type,
                "bucket_name": bucket_name,
                "error": str(e),
                "status": "error"
            }
            return (error_result, file_path)

class DeleteFileByPath:
    """
    Нода для удаления файла по абсолютному или относительному пути
    Подходит для очистки временных файлов после загрузки в Minio
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "file_path": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "tooltip": "Путь к файлу, который нужно удалить"
                    },
                ),
                "ignore_missing": ("BOOLEAN", {"default": True}),
            },
        }

    CATEGORY = "ComfyUI-API-Tools"
    FUNCTION = "main"
    RETURN_TYPES = ("JSON",)
    RETURN_NAMES = ("result",)

    def main(self, file_path, ignore_missing):
        path = (file_path or "").strip()
        if not path:
            return ({
                "status": "error",
                "message": "Путь к файлу не может быть пустым",
            },)

        try:
            if os.path.exists(path):
                os.remove(path)
                return ({
                    "status": "success",
                    "deleted_path": path,
                },)
            else:
                if ignore_missing:
                    return ({
                        "status": "skipped",
                        "message": "Файл не найден, пропущено",
                        "deleted_path": path,
                    },)
                else:
                    return ({
                        "status": "error",
                        "message": f"Файл не найден: {path}",
                    },)
        except Exception as e:
            return ({
                "status": "error",
                "message": str(e),
                "deleted_path": path,
            },)

class SaveMultipleFilesToMinio:
    """
    Нода для сохранения нескольких файлов в Minio по путям к файлам на диске
    Поддерживает изображения, видео, GIF и другие типы файлов
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "config": ("JSON",),
                "file_paths": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": True,
                        "tooltip": "Пути к файлам (по одному на строку)"
                    },
                ),
                "type": (
                    ["input", "output"],
                    {"default": "output"},
                ),
                "filename_prefix": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "tooltip": "Префикс для имен файлов (если пустой, используются оригинальные имена)"
                    },
                ),
                "expires_hours": (
                    "INT",
                    {"default": 1, "min": 1, "max": 168, "step": 1, "tooltip": "Время жизни URL в часах (1-168)"},
                ),
            },
        }

    CATEGORY = "ComfyUI-API-Tools"
    FUNCTION = "main"
    RETURN_TYPES = ("JSON",)

    def main(self, config, file_paths, type, filename_prefix, expires_hours):
        # Получаем конфигурацию
        config_data = get_config_data(config)
        
        if not file_paths.strip():
            raise Exception("Пути к файлам не могут быть пустыми")
        
        # Разбиваем пути по строкам и очищаем от пустых строк
        paths = [path.strip() for path in file_paths.split('\n') if path.strip()]
        
        if not paths:
            raise Exception("Не найдено ни одного валидного пути к файлу")
        
        # Валидация входных данных
        expires_hours = validate_expires_hours(expires_hours)
        
        try:
            # Используем singleton для переиспользования клиента
            minio_client = MinioHandler.get_instance()
        except Exception as e:
            error_msg = f"Ошибка инициализации Minio клиента: {str(e)}"
            logger.error(f"[SaveMultipleFilesToMinio] {error_msg}", exc_info=True)
            raise Exception(error_msg)
        
        # Определяем bucket
        if type == 'input':
            bucket_name = config_data["COMFYINPUT_BUCKET"]
        else:
            bucket_name = config_data["COMFYOUTPUT_BUCKET"]

        if not minio_client.is_minio_connected(bucket_name):
            error_detail = minio_client.get_last_error() or "Неизвестная ошибка подключения"
            error_msg = f"Failed to connect to Minio: {error_detail}"
            logger.error(f"[SaveMultipleFilesToMinio] {error_msg}")
            raise Exception(error_msg)
        
        results = []
        
        for file_path in paths:
            try:
                # Валидация пути к файлу (защита от path traversal)
                try:
                    validated_path = validate_file_path(file_path, allow_absolute=True)
                except ValueError as e:
                    logger.warning(f"[SaveMultipleFilesToMinio] Пропуск невалидного пути {file_path}: {e}")
                    error_result = {
                        "filename": os.path.basename(file_path),
                        "original_path": file_path,
                        "type": type,
                        "bucket_name": bucket_name,
                        "error": f"Невалидный путь: {e}",
                        "status": "error"
                    }
                    results.append(error_result)
                    continue
                
                # Проверяем существование файла
                if not os.path.exists(validated_path):
                    error_result = {
                        "filename": os.path.basename(validated_path),
                        "original_path": validated_path,
                        "type": type,
                        "bucket_name": bucket_name,
                        "error": f"Файл не найден: {validated_path}",
                        "status": "error"
                    }
                    results.append(error_result)
                    continue
                
                # Проверяем размер файла
                try:
                    validate_file_size(validated_path, MAX_FILE_SIZE_GENERAL)
                except ValueError as e:
                    logger.warning(f"[SaveMultipleFilesToMinio] Файл слишком большой {validated_path}: {e}")
                    error_result = {
                        "filename": os.path.basename(validated_path),
                        "original_path": validated_path,
                        "type": type,
                        "bucket_name": bucket_name,
                        "error": str(e),
                        "status": "error"
                    }
                    results.append(error_result)
                    continue
                
                # Формируем имя объекта в Minio
                original_filename = os.path.basename(validated_path)
                if filename_prefix.strip():
                    file_extension = os.path.splitext(original_filename)[1]
                    object_name = f"{filename_prefix}-{datetime.datetime.now().strftime('%Y%m%d')}-{uuid.uuid1()}{file_extension}"
                else:
                    object_name = original_filename
                
                # Загружаем файл в Minio
                minio_client.put_file_by_path(
                    bucket_name=bucket_name,
                    file_path=validated_path,
                    object_name=object_name
                )
                
                # Получаем URL для доступа к файлу
                url = minio_client.get_file_url_by_name(
                    bucket_name=bucket_name,
                    file_name=object_name,
                    expires_hours=expires_hours,
                )
                
                # Получаем информацию о файле
                file_size = os.path.getsize(validated_path)
                file_extension = os.path.splitext(validated_path)[1].lower()
                
                result = {
                    "filename": object_name,
                    "original_path": validated_path,
                    "type": type,
                    "bucket_name": bucket_name,
                    "url": url,
                    "file_size": file_size,
                    "file_extension": file_extension,
                    "status": "success"
                }
                
                results.append(result)
                
            except Exception as e:
                logger.error(f"[SaveMultipleFilesToMinio] Ошибка при обработке файла {file_path}: {e}", exc_info=True)
                error_result = {
                    "filename": os.path.basename(file_path),
                    "original_path": file_path,
                    "type": type,
                    "bucket_name": bucket_name,
                    "error": str(e),
                    "status": "error"
                }
                results.append(error_result)
        
        return results

class ExtractFilePaths:
    """
    Нода для извлечения путей к файлам из различных форматов входных данных
    Поддерживает форматы: [false, ["path1", "path2"]] или ["path1", "path2"]
    """

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "input_data": (
                    "JSON",
                    {
                        "tooltip": "Данные в формате [false, [\"path1\", \"path2\"]] или [\"path1\", \"path2\"]"
                    },
                ),
                "extract_mode": (
                    ["auto", "from_array", "from_nested"],
                    {"default": "auto"},
                ),
                "file_filter": (
                    "STRING",
                    {
                        "default": "",
                        "tooltip": "Фильтр по расширению файла (например: .mp4, .png, .jpg). Если пустой - возвращает все файлы"
                    },
                ),
                "return_single": (
                    "BOOLEAN",
                    {"default": False},
                ),
            },
        }

    CATEGORY = "ComfyUI-API-Tools"
    FUNCTION = "main"
    RETURN_TYPES = ("JSON", "STRING")
    RETURN_NAMES = ("file_paths", "file_path")

    def main(self, input_data, extract_mode, file_filter, return_single):
        try:
            file_paths = []
            
            # Если input_data приходит как строка, пытаемся распарсить как JSON
            if isinstance(input_data, str):
                try:
                    parsed_data = json.loads(input_data)
                    input_data = parsed_data
                except (json.JSONDecodeError, TypeError, ValueError):
                    # Если не удалось распарсить, считаем это одиночным путем
                    file_paths = [input_data]
                    input_data = None
            
            if extract_mode == "auto" and input_data is not None:
                # Автоматическое определение формата
                if isinstance(input_data, list) and len(input_data) >= 2:
                    # Проверяем формат [false, ["path1", "path2"]]
                    if isinstance(input_data[1], list):
                        file_paths = input_data[1]
                    # Проверяем формат ["path1", "path2"]
                    elif all(isinstance(item, str) for item in input_data):
                        file_paths = input_data
                elif isinstance(input_data, list) and len(input_data) == 1:
                    # Проверяем формат [["path1", "path2"]]
                    if isinstance(input_data[0], list):
                        file_paths = input_data[0]
                elif isinstance(input_data, str):
                    # Одиночный путь
                    file_paths = [input_data]
                    
            elif extract_mode == "from_array" and input_data is not None:
                # Извлекаем из простого массива ["path1", "path2"]
                if isinstance(input_data, list):
                    file_paths = [item for item in input_data if isinstance(item, str)]
                elif isinstance(input_data, str):
                    file_paths = [input_data]
                    
            elif extract_mode == "from_nested" and input_data is not None:
                # Извлекаем из вложенного формата [false, ["path1", "path2"]]
                if isinstance(input_data, list) and len(input_data) >= 2:
                    if isinstance(input_data[1], list):
                        file_paths = [item for item in input_data[1] if isinstance(item, str)]
                elif isinstance(input_data, list) and len(input_data) == 1:
                    if isinstance(input_data[0], list):
                        file_paths = [item for item in input_data[0] if isinstance(item, str)]
            
            # Фильтруем только валидные пути
            valid_paths = []
            for path in file_paths:
                if isinstance(path, str) and path.strip():
                    valid_paths.append(path.strip())
            
            # Применяем фильтр по расширению файла
            filtered_paths = []
            if file_filter.strip():
                filter_ext = file_filter.strip().lower()
                if not filter_ext.startswith('.'):
                    filter_ext = '.' + filter_ext
                
                for path in valid_paths:
                    if path.lower().endswith(filter_ext):
                        filtered_paths.append(path)
            else:
                filtered_paths = valid_paths
            
            # Если нужно вернуть только один файл
            if return_single and filtered_paths:
                filtered_paths = [filtered_paths[0]]  # Берем только первый файл
            
            result = {
                "file_paths": filtered_paths,
                "count": len(filtered_paths),
                "original_input": input_data,
                "extract_mode": extract_mode,
                "file_filter": file_filter,
                "return_single": return_single,
                "status": "success"
            }
            
            # Дополнительный удобный выход: одиночный путь как STRING
            single_path = filtered_paths[0] if filtered_paths else ""
            return (result, single_path)
            
        except Exception as e:
            error_result = {
                "file_paths": [],
                "count": 0,
                "original_input": input_data,
                "extract_mode": extract_mode,
                "file_filter": file_filter,
                "return_single": return_single,
                "error": str(e),
                "status": "error"
            }
            return (error_result, "")
