# ComfyUI API Tools

Extension for ComfyUI that integrates MinIO for saving and loading media files
(images, videos, GIFs) with optional compression.

> Russian README: `README.md`

## Features

- Save images, videos, and GIFs to MinIO
- Load media files from MinIO
- Compression options for all media types
- Flexible nodes with configurable parameters
- Format support (PNG, JPG, WebP for images; MP4 for video)
- File size and image dimension validation
- Detailed error handling
- Resource and temp file cleanup
- Operation timeouts

## Installation

```bash
pip install -r requirements.txt
```

## Nodes

| Name | Description |
|------|-------------|
| Set Minio Config | Configure MinIO connection |
| Save Image To Minio | Save images with compression options |
| Save Video To Minio | Save videos with compression options |
| Save GIF To Minio | Save GIFs with optimization options |
| Load Media From Minio | Load media files from MinIO |
| Save File To Minio | Save a file by local path |
| Save Multiple Files To Minio | Save multiple files by local paths |
| Extract File Paths | Extract file paths from different input formats |
| Delete File By Path | Delete a local file by path |

## Usage

1. **MinIO setup**
   - Add the "Set Minio Config" node to your workflow
   - Provide connection parameters:
     - **Host**: `minio.example.local` (example host)
     - **Port**: `9000`
     - **Access Key**: `YOUR_MINIO_ACCESS_KEY`
     - **Secret Key**: `YOUR_MINIO_SECRET_KEY`
     - **Buckets**: `comfyinput` and `comfyoutput` (or your buckets)

2. **Saving media**
   - **Save Image To Minio**: for images (PNG, JPG, WebP)
     - Compression settings: quality, format
   - **Save Video To Minio**: for videos (MP4)
     - Compression settings: CRF, FPS (requires FFmpeg)
     - When compression is disabled, the first frame is saved as PNG with `.png` extension and `media_type = image`
   - **Save GIF To Minio**: for GIF animations
     - Optimization settings: frame duration, optimization
     - When compression is disabled, the first frame is saved as PNG with `.png` extension and `media_type = image`

3. **Loading media**
   - Use "Load Media From Minio" to load files
   - For videos and GIFs, only the first frame is returned

4. **Saving files by path**
   - **Save File To Minio**: save a single file by local path
     - Supports any file type (images, videos, documents, archives)
     - Automatic MIME type detection
     - Flexible MinIO object naming
     - File size validation
   - **Save Multiple Files To Minio**: save multiple files at once
     - Batch upload support
     - Filename prefixes
     - Per-file error handling
     - File size validation for each file

5. **Deleting files**
   - **Delete File By Path**: delete a local file by path
     - Useful for cleaning up temporary files after upload
     - Option to ignore missing files

## New file-by-path features

### Save File To Minio
Saves a single file to MinIO by local path.

**Parameters:**
- `config` - MinIO config (from Set Minio Config node)
- `file_path` - Local file path
- `type` - Bucket type: "input" or "output"
- `object_name` - MinIO object name (optional)
- `expires_hours` - URL TTL in hours (1-168)

**Supported file types:**
- Images: PNG, JPG, JPEG, GIF, BMP, TIFF, WebP
- Videos: MP4, AVI, MOV, MKV, WEBM
- Documents: PDF, TXT, DOC, DOCX
- Archives: ZIP, RAR, 7Z
- Any other file types

### Save Multiple Files To Minio
Saves multiple files to MinIO by local paths.

**Parameters:**
- `config` - MinIO config (from Set Minio Config node)
- `file_paths` - Paths, one per line
- `type` - Bucket type: "input" or "output"
- `filename_prefix` - Optional filename prefix
- `expires_hours` - URL TTL in hours (1-168)

**Example input:**
```
/path/to/image1.jpg
/path/to/video.mp4
/path/to/document.pdf
```

### Extract File Paths
Extracts file paths from different input formats.

**Parameters:**
- `input_data` - Data in format [false, ["path1", "path2"]] or ["path1", "path2"]
- `extract_mode` - "auto", "from_array", "from_nested"
- `file_filter` - Extension filter (e.g. .mp4, .png, .jpg)
- `return_single` - Return only one file (first match)

**Supported formats:**
- `[false, ["/path/to/file1.png", "/path/to/file2.mp4"]]` - nested format
- `["/path/to/file1.png", "/path/to/file2.mp4"]` - plain array
- `[["/path/to/file1.png", "/path/to/file2.mp4"]]` - array inside array
- `"/path/to/single/file.png"` - single path

**Examples:**
- MP4 filter: `file_filter = ".mp4"` → returns only MP4 files
- Single file: `return_single = true` → returns only the first found file
- Combined: `file_filter = ".mp4"` + `return_single = true`

**Returns:**
```json
{
  "file_paths": ["/app/temp/Animate_00002.mp4"],
  "count": 1,
  "original_input": [false, ["/app/temp/Animate_00002.png", "/app/temp/Animate_00002.mp4"]],
  "extract_mode": "auto",
  "file_filter": ".mp4",
  "return_single": true,
  "status": "success"
}
```

### Delete File By Path
Deletes a local file by path. Useful for cleaning temporary files after upload.

**Parameters:**
- `file_path` - Local file path
- `ignore_missing` - Ignore missing files (default: True)

**Returns:**
```json
{
  "status": "success",
  "deleted_path": "/path/to/file.jpg"
}
```

**Status examples:**
- `"success"` - file deleted
- `"skipped"` - file not found, ignored
- `"error"` - an error occurred

## Connection troubleshooting

If you run into MinIO connection issues:

1. **Check MinIO health**:
   ```bash
   docker exec comfyui-comfyui-gpu0-1 curl -s http://host.docker.internal:9000/minio/health/live
   ```

2. **List buckets**:
   ```bash
   docker exec comfyui-comfyui-gpu0-1 python -c "
   from minio import Minio
   client = Minio('minio.example.local:9000', access_key='YOUR_MINIO_ACCESS_KEY', secret_key='YOUR_MINIO_SECRET_KEY', secure=False)
   buckets = client.list_buckets()
   for bucket in buckets:
       print(f'- {bucket.name}')
   "
   ```

## Limits and validation

### File size limits
- **Images**: max 100 MB
- **Videos**: max 500 MB
- **GIFs**: max 200 MB
- **General files**: max 500 MB

### Image dimension limits
- **Max dimensions**: 10000x10000 px
- Larger images are rejected with a clear error message

### Operation timeouts
- **File upload**: 5 minutes (300 seconds)
- **File download**: 5 minutes (300 seconds)
- **Video processing (FFmpeg)**: 10 minutes (600 seconds)

### Error handling
- All errors are logged with details
- Errors for batch uploads are handled per file
- If no image is processed, an exception is raised
- Partial failures produce a warning with count of successful files

## Configuration

Settings are stored in `minio_config.json` under the ComfyUI output directory.

### Environment variables
You can also configure via environment variables:
- `MINIO_HOST` - MinIO host
- `MINIO_PORT` - MinIO port
- `MINIO_ENDPOINT` - endpoint in "host:port" format
- `MINIO_ACCESS_KEY` or `MINIO_ROOT_USER` - access key
- `MINIO_SECRET_KEY` or `MINIO_ROOT_PASSWORD` - secret key
- `COMFYINPUT_BUCKET` - bucket for input files
- `COMFYOUTPUT_BUCKET` - bucket for output files
- `MINIO_SECURE` - use HTTPS (true/false)

### .env file
You can use a `.env` file if your runtime loads it (for example via docker-compose or direnv).
An example is provided: `.env.example`.
