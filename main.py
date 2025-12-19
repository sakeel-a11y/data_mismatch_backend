from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import pandas as pd
import io
import os
import shutil

app = FastAPI()

# Enable CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

TEMP_DIR = "temp_files"
os.makedirs(TEMP_DIR, exist_ok=True)

def normalize_id(val):
    """Normalize ID to string, removing 'l:' prefix, .0 for floats, and trimming whitespace."""
    if pd.isna(val):
        return ""
    s_val = str(val).strip()
    
    # Remove 'l:' prefix if present (common in FB lead exports)
    if s_val.lower().startswith("l:"):
        s_val = s_val[2:]
        
    # Handle scientific notation or float conversions if any (e.g. '123.0' -> '123')
    if s_val.endswith(".0"):
        s_val = s_val[:-2]
        
    return s_val

@app.post("/analyze")
async def analyze_files(
    full_list: UploadFile = File(...),
    reference_list: UploadFile = File(...)
):
    """
    Compares two files and finds records in 'full_list' that are NOT in 'reference_list'.
    """
    try:
        # Save uploaded files temporarily
        full_path = os.path.join(TEMP_DIR, full_list.filename)
        ref_path = os.path.join(TEMP_DIR, reference_list.filename)
        
        with open(full_path, "wb") as f:
            shutil.copyfileobj(full_list.file, f)
        with open(ref_path, "wb") as f:
            shutil.copyfileobj(reference_list.file, f)

        # Read files into Pandas DataFrames
        # Auto-detect engine for csv/excel
        def read_file(path):
            if path.endswith('.csv'):
                return pd.read_csv(path)
            elif path.endswith(('.xls', '.xlsx')):
                return pd.read_excel(path)
            else:
                raise ValueError("Unsupported file format")

        df_full = read_file(full_path)
        df_ref = read_file(ref_path)

        # Clean column names (strip whitespace)
        df_full.columns = df_full.columns.str.strip()
        df_ref.columns = df_ref.columns.str.strip()

        # Identify ID column
        # Priority: 'id', 'ID', 'Id', or first column
        id_col_full = next((c for c in df_full.columns if c.lower() == 'id'), df_full.columns[0])
        id_col_ref = next((c for c in df_ref.columns if c.lower() == 'id'), df_ref.columns[0])
        
        print(f"Using ID columns: Full='{id_col_full}', Ref='{id_col_ref}'")

        # Normalize IDs for existence check
        # We create a set of 'normalized IDs' from the reference list
        ref_ids = set(df_ref[id_col_ref].apply(normalize_id))

        # Filter df_full where ID is NOT in ref_ids
        # We use apply to normalize the full list ID before checking
        missing_mask = df_full[id_col_full].apply(normalize_id).apply(lambda x: x not in ref_ids)
        df_missing = df_full[missing_mask]

        output_filename = "missing_data_output.xlsx"
        output_path = os.path.join(TEMP_DIR, output_filename)
        df_missing.to_excel(output_path, index=False)
        
        return {
            "status": "success",
            "total_records_full": len(df_full),
            "total_records_ref": len(df_ref),
            "missing_records_found": len(df_missing),
            "download_url": f"/download/{output_filename}"
        }

    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/download/{filename}")
async def download_file(filename: str):
    file_path = os.path.join(TEMP_DIR, filename)
    if os.path.exists(file_path):
        return FileResponse(file_path, filename=filename, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    raise HTTPException(status_code=404, detail="File not found")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
