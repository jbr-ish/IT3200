import hashlib
import os

# Maximum allowed file size: 10 MB (in bytes)
MAX_FILE_SIZE = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".txt"}


# Calculates the SHA-256 fingerprint of a file.
def calculate_sha256(file_path: str) -> str:
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(4096):
            sha256.update(chunk)
    return sha256.hexdigest()


# Validates .pdf and .txt files for size, duplicates, and content integrity.
# Returns a dictionary report suitable for JSON logging.
def validate_file(file_path: str, known_hashes: set) -> dict:
    reasons = []
    file_name = os.path.basename(file_path)
    _, ext = os.path.splitext(file_name.lower())

    # 1. Size & Integrity Check
    file_size = os.path.getsize(file_path)
    if file_size == 0:
        reasons.append("File is empty (0 bytes) or corrupted.")
    elif file_size > MAX_FILE_SIZE:
        reasons.append(f"File exceeds maximum size of {MAX_FILE_SIZE} bytes.")

    # 2. Calculate SHA-256 Hash
    file_hash = calculate_sha256(file_path)

    # 3. Duplicate Detection
    if file_hash in known_hashes:
        reasons.append("Duplicate file detected (SHA-256 hash already exists).")

    # 4. Extension & Content Integrity Check
    if ext not in ALLOWED_EXTENSIONS:
        reasons.append(f"Unsupported file extension: '{ext}'. Only .pdf and .txt are allowed.")
    else:
        with open(file_path, "rb") as f:
            header = f.read(8)

        # Catch disguised Windows executables regardless of extension
        if header.startswith(b"MZ"):
            reasons.append("Suspicious file detected: Windows executable signature found.")
        elif ext == ".pdf" and not header.startswith(b"%PDF"):
            reasons.append("File content does not match '.pdf' signature (possible spoofed extension).")
        elif ext == ".txt":
            # Ensure .txt files contain readable UTF-8 text rather than binary data
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    f.read(1024)
            except UnicodeDecodeError:
                reasons.append("Invalid .txt file: contains unreadable binary data.")

    return {
        "file_name": file_name,
        "valid": len(reasons) == 0,
        "size_bytes": file_size,
        "sha256": file_hash,
        "reasons": reasons,
    }