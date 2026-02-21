# Flyer Product Matching System

A Flask-based application for matching Excel product lists to image files with strict matching rules, barcode safety, and InDesign export functionality.

## Features

- **Excel Input**: Accepts `.xlsx`, `.xls`, `.xlsb` files with required columns
- **Barcode Safety**: Treats barcodes as strings always (no float conversion)
- **Category-Based Indexing**: Each page maps to exactly one category with configurable recursion
- **Strict Matching**: Exact barcode/name matching with no fuzzy auto-accepts
- **Idempotent Recheck**: Multiple recheck operations don't create duplicates
- **InDesign Export**: UTF-16 LE formatted text files with Windows image paths
- **Manual Review**: UI for handling missing items with candidate suggestions

## Installation

### Prerequisites

- Python 3.8 or higher
- Windows OS (for proper path handling)

### Setup

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure categories** (edit `config/categories.json`):
   - Set `SOURCE_FOLDERS` with actual Windows paths to your image directories
   - Configure `CATEGORY_NONRECURSIVE` for non-recursive categories
   - Set `BARCODE_FIRST_CATEGORIES` as needed
   
   Example:
   ```json
   {
     "SOURCE_FOLDERS": {
       "All Products": ["E:\\Images\\All Products"],
       "Fruits & Vegetables": ["E:\\Images\\Fruits", "E:\\Images\\Vegetables"]
     }
   }
   ```

3. **Create required directories**:
   ```bash
   mkdir uploads
   mkdir OUTPUT
   ```

## Usage

### Start the Application

```bash
python app.py
```

The application will be available at `http://localhost:5000`

### Workflow

1. **Upload Excel**: Upload your product list with required columns:
   - PAGE
   - PRODUCT NAME
   - BARCODE
   - CUTTING PRICE
   - OFFER PRICE

2. **Map Pages**: Assign each page to a category and optionally enable barcode-first matching

3. **Review Results**: 
   - Matched items are shown with green indicators
   - Missing items show candidate suggestions
   - Accept candidates or manually upload images

4. **Recheck**: Click recheck button to repair missing files (idempotent)

5. **Export**: Download InDesign-ready text files from OUTPUT/PAGE-X/ directories

## Configuration Details

### config/categories.json

- **SOURCE_FOLDERS**: Category → list of Windows paths to search
- **CATEGORY_NONRECURSIVE**: List of categories to search non-recursively (immediate files only)
- **CATEGORY_ALLOWED_EXTS**: Per-category file extension restrictions
- **VALID_EXTS**: Global allowed extensions
- **EXT_PRIORITY**: Extension priority for selecting best match
- **BARCODE_FIRST_CATEGORIES**: Categories using barcode-first matching
- **LEADING_ZERO_VARIANTS**: Enable/disable barcode variant generation

### Important Rules

1. **"All Products" is NOT a wildcard**: Only searches folders explicitly listed for it
2. **Barcodes are always strings**: Never converted to floats, digits-only output
3. **No fuzzy matching**: Only exact normalized matches are auto-accepted
4. **Idempotent recheck**: Multiple recheck operations are safe and won't create duplicates

## File Structure

```
Flyer Application Test/
├── app.py                      # Flask application
├── normalization.py            # Text/barcode normalization
├── indexing.py                 # Category-based indexing
├── matching.py                 # Strict matching logic
├── manifest.py                 # Manifest operations
├── copying.py                  # Idempotent file copying
├── excel_handler.py            # Excel reading with barcode safety
├── indesign_output.py          # InDesign file generation
├── test_system.py              # Pytest test suite
├── requirements.txt            # Python dependencies
├── config/
│   └── categories.json         # Configuration file
├── templates/
│   ├── base.html
│   ├── upload.html
│   ├── mapping.html
│   └── results.html
├── uploads/                    # Uploaded Excel files
└── OUTPUT/                     # Output directory
    └── PAGE-X/                 # Per-page output
        ├── PAGE-X_manifest.json
        ├── PAGE-X_InDesign.txt
        └── [image files]
```

## Testing

Run the test suite:

```bash
pytest test_system.py -v
```

Tests cover:
- Normalization (text and barcode)
- Barcode precision and variant generation
- Category indexing (recursive/non-recursive)
- Strict matching logic
- Manifest operations
- Recheck idempotency

## API Endpoints

- `GET /` - Upload page
- `POST /upload` - Handle Excel upload
- `GET /mapping` - Page mapping interface
- `POST /process_mapping` - Process mapping and perform matching
- `GET /results` - Results page
- `POST /recheck_page/<page_number>` - Recheck and repair page
- `POST /accept_candidate` - Accept candidate image
- `POST /upload_manual` - Manual image upload
- `GET /debug_page/<page_number>` - Debug information (JSON)

## Troubleshooting

### Excel Upload Fails

- Ensure required columns exist (case-insensitive)
- Check file format is .xlsx, .xls, or .xlsb

### Images Not Found

- Verify SOURCE_FOLDERS paths in config/categories.json
- Check file extensions match VALID_EXTS or CATEGORY_ALLOWED_EXTS
- Verify category recursion settings

### Barcodes Display as Scientific Notation

The system handles this automatically by:
- Reading barcodes as strings
- Normalizing to digits-only
- Stripping trailing `.0`

### Recheck Creates Duplicates

This should never happen. If it does:
1. Check manifest file exists
2. Review debug endpoint output
3. Verify file paths are consistent

## License

Proprietary - Internal Use Only
