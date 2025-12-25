import os
import shutil
import tempfile
import mimetypes
import magic  # <-- Import the python-magic library
import google.generativeai as genai
from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    UploadFile,
    File,
    Form,
    status,
)
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

# --- Configuration ---

# Load environment variables. These MUST be set in your environment.
# 1. Your Google API Key for Generative AI
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

# 2. The secret bearer token your API will require
API_BEARER_TOKEN = os.getenv("API_BEARER_TOKEN")

# 3. [Optional] The Gemini model name to use
GEMINI_MODEL_NAME = os.getenv("GEMINI_MODEL_NAME", "gemini-2.5-flash")

# 4. Define the allowed audio MIME types supported by the API
ALLOWED_MIME_TYPES = {
    "audio/wav",
    "audio/mp3",
    "audio/aiff",
    "audio/aac",
    "audio/ogg",
    "audio/flac",
}

# 5. Define a map to normalize non-standard MIME types
MIME_TYPE_NORMALIZATION_MAP = {
    "audio/x-wav": "audio/wav",
    "audio/x-aiff": "audio/aiff",
    "audio/x-aac": "audio/aac",
    "audio/x-ogg": "audio/ogg",
    "audio/x-flac": "audio/flac",
    "audio/mpeg": "audio/mp3",  # Normalize mpeg to mp3
}

# 6. Define timeout for long requests (in seconds)
# 10 minutes = 600 seconds
REQUEST_TIMEOUT_SECONDS = 1200


# --- Error Handling & Startup Checks ---

if not GOOGLE_API_KEY:
    raise RuntimeError("GOOGLE_API_KEY environment variable not set.")
if not API_BEARER_TOKEN:
    raise RuntimeError("API_BEARER_TOKEN environment variable not set.")

print(f"Using Gemini Model: {GEMINI_MODEL_NAME}")

# Configure the Google GenAI client
try:
    genai.configure(api_key=GOOGLE_API_KEY)
except Exception as e:
    raise RuntimeError(f"Failed to configure Google GenAI client: {e}")

# --- Authentication ---

# Define the security scheme
bearer_scheme = HTTPBearer()

async def check_auth(creds: HTTPAuthorizationCredentials = Depends(bearer_scheme)):
    """
    Dependency function to validate the bearer token.
    """
    if not creds or creds.scheme != "Bearer" or creds.credentials != API_BEARER_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return True

# --- FastAPI Application ---

app = FastAPI(
    title="Gemini Audio Analysis API",
    description="Upload an audio file and a prompt to get a text description.",
    version="1.0.0",
)

@app.post("/describe-audio")
async def describe_audio(
    prompt: str = Form(...),
    audio_file: UploadFile = File(...),
    is_authenticated: bool = Depends(check_auth),
):
    """
    This endpoint accepts an audio file and a text prompt.
    It returns a text-based description from the Gemini model.

    - **prompt**: The text prompt to guide the AI (e.g., "Describe this audio clip").
    - **audio_file**: The audio file (.mp3, .wav, etc.) to analyze.
    """
    
    temp_file_path = None
    final_mime_type = None # Define here to use in error handling
    try:
        # FastAPI's UploadFile is an in-memory file.
        # The Google SDK's `upload_file` needs a file path.
        # We create a temporary file to bridge this gap.
        
        # Create a named temporary file, preserving the original extension
        file_suffix = os.path.splitext(audio_file.filename)[1]
        with tempfile.NamedTemporaryFile(delete=False, suffix=file_suffix) as temp_file:
            # Write the uploaded file's content to the temporary file
            shutil.copyfileobj(audio_file.file, temp_file)
            temp_file_path = temp_file.name

        print(f"Temporary file created at: {temp_file_path}")

        # --- MIME Type Detection (Robust) ---
        
        # 1. Try to detect from file content (magic bytes)
        try:
            # Initialize the magic library to return MIME types
            mime_detector = magic.Magic(mime=True)
            # Detect the MIME type from the temporary file
            detected_mime_type = mime_detector.from_file(temp_file_path)
            
            print(f"Detected MIME from file content: {detected_mime_type}")
            
            # If magic detects a valid audio type, use it.
            if detected_mime_type and detected_mime_type.startswith("audio/"):
                final_mime_type = detected_mime_type
        except Exception as e:
            # This can happen if libmagic is not installed correctly
            print(f"python-magic library error (is it installed?): {e}")
            # We will continue to the fallback methods

        # 2. If content detection fails, fall back to client/filename
        if not final_mime_type:
            print("Falling back to client-provided type or filename guessing.")
            client_mime_type = audio_file.content_type
            print(f"Client-provided MIME type: {client_mime_type}")

            # Trust the client ONLY if it's specific (not generic)
            if client_mime_type and client_mime_type != "application/octet-stream":
                final_mime_type = client_mime_type
            else:
                # If client is generic, try guessing from the filename
                print("Client type is generic. Attempting to guess from filename...")
                filename_mime_type, _ = mimetypes.guess_type(audio_file.filename)
                
                if filename_mime_type:
                    print(f"Guessed MIME type from filename: {filename_mime_type}")
                    final_mime_type = filename_mime_type
                else:
                    print("Could not guess MIME type from filename.")

        # 3. Check if we determined any MIME type at all.
        if not final_mime_type:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Could not determine a valid audio MIME type for file '{audio_file.filename}'. "
                       "Please upload a valid audio file."
            )

        # 4. Normalize non-standard MIME types
        if final_mime_type in MIME_TYPE_NORMALIZATION_MAP:
            normalized_type = MIME_TYPE_NORMALIZATION_MAP[final_mime_type]
            print(f"Normalized MIME type from '{final_mime_type}' to '{normalized_type}'")
            final_mime_type = normalized_type
        
        print(f"Using final MIME type for upload: {final_mime_type}")
        # --- End MIME Type Detection ---

        # 1. Upload the file to the Google AI backend
        print("Uploading file to Google...")
        # We pass our validated final_mime_type
        myfile = genai.upload_file(
            path=temp_file_path,
            mime_type=final_mime_type
        )
        
        # Wait for the file to be processed
        while myfile.state.name == "PROCESSING":
            print("File is processing...")
            # You might want a small delay here
            myfile = genai.get_file(myfile.name)
            
        if myfile.state.name == "FAILED":
             raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Google API failed to process file: {myfile.state.name}"
            )

        print("File upload complete.")

        # 2. Generate content using the uploaded file and prompt
        print(f"Generating content (timeout: {REQUEST_TIMEOUT_SECONDS}s)...")
        model = genai.GenerativeModel(model_name=GEMINI_MODEL_NAME)
        
        # Pass the prompt and the file object to the model
        # ** ADDED request_options with timeout **
        response = model.generate_content(
            [prompt, myfile],
            request_options={"timeout": REQUEST_TIMEOUT_SECONDS}
        )

        # 3. Clean up the uploaded file from Google's side
        print("Deleting uploaded file from Google...")
        genai.delete_file(myfile.name)

        # 4. Return the response
        return {"description": response.text}

    except Exception as e:
        # Check if the error is related to an unsupported file type
        # This is a bit of a guess, but "Unsupported" or "MIME" are good keywords
        error_str = str(e).lower()
        if "unsupported" in error_str or "mime" in error_str:
            # This is likely an upload failure due to the file type.
            # Now we provide the specific error message as requested.
            print(f"File upload failed, likely due to unsupported type: {final_mime_type}")
            allowed_types_str = ", ".join(sorted(ALLOWED_MIME_TYPES))
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File type '{final_mime_type}' was rejected by the API. "
                       f"Supported types are: {allowed_types_str}"
            )
        
        # Check for Google API timeout
        if "timeout" in error_str:
            print(f"Google API request timed out after {REQUEST_TIMEOUT_SECONDS}s.")
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail=f"The audio processing request timed out after {REQUEST_TIMEOUT_SECONDS} seconds. "
                       "The file may be too long."
            )

        # Handle other potential errors from the Google API or file system
        print(f"An error occurred: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"An error occurred: {str(e)}",
        )
        
    finally:
        # 4. Clean up the temporary file from the local server
        if audio_file:
            await audio_file.close()
            
        if temp_file_path and os.path.exists(temp_file_path):
            os.unlink(temp_file_path)
            print(f"Temporary file deleted: {temp_file_path}")

@app.get("/")
async def root():
    return {"message": "Welcome to the Gemini Audio Analysis API. POST to /describe-audio."}