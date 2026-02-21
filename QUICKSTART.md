# QUICK START GUIDE

## 🚀 Get Started in 3 Steps

### Step 1: Install Dependencies
```bash
pip install -r requirements.txt
```

### Step 2: Configure Image Paths
Edit `config/categories.json` and update the `SOURCE_FOLDERS` with your actual Windows paths:

```json
{
  "SOURCE_FOLDERS": {
    "All Products": [
      "E:\\Your\\Actual\\Path\\To\\All Products"
    ],
    "Fruits & Vegetables": [
      "E:\\Your\\Actual\\Path\\To\\Fruits",
      "E:\\Your\\Actual\\Path\\To\\Vegetables"
    ]
  }
}
```

**Important**: Replace the example paths with your real image folder locations.

### Step 3: Run the Application
```bash
python app.py
```

Then open your browser to: **http://localhost:5000**

---

## 📋 Excel File Requirements

Your Excel file MUST have these columns (case-insensitive):
- **PAGE** - Page number (integer)
- **PRODUCT NAME** - Product name (text)
- **BARCODE** - Barcode (will be treated as string, digits-only)
- **CUTTING PRICE** - Original price
- **OFFER PRICE** - Sale price

---

## 🔄 Typical Workflow

1. **Upload Excel** → Browse and upload your product list
2. **Map Pages** → Assign each page to a category
3. **Review Results** → Check matched items (green) and missing items (yellow)
4. **Handle Missing Items**:
   - Click candidate thumbnails to accept them
   - Or upload images manually
5. **Export** → Find InDesign files in `OUTPUT/PAGE-X/PAGE-X_InDesign.txt`

---

## ⚙️ Key Configuration Options

### Barcode-First Matching
Check the "Use Barcode-First Matching" box for pages where barcode matching should take priority over name matching.

### Non-Recursive Scanning
Add category names to `CATEGORY_NONRECURSIVE` in config to scan only the immediate folder (no subfolders).

Example:
```json
"CATEGORY_NONRECURSIVE": [
  "All Products"
]
```

### Extension Priority
Images are selected based on extension priority if multiple matches exist:
```json
"EXT_PRIORITY": [".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"]
```

---

## 🧪 Testing

Run the test suite to verify everything works:
```bash
pytest test_system.py -v
```

---

## 🔍 Debug Features

- Click **Debug** button on any page to see JSON details
- Visit `/debug_page/<page_number>` directly for debugging
- Check `OUTPUT/PAGE-X/PAGE-X_manifest.json` for file tracking

---

## ❗ Common Issues

**Problem**: No images found
- **Solution**: Verify paths in `config/categories.json` are correct Windows paths
- Check that image extensions match `VALID_EXTS` or `CATEGORY_ALLOWED_EXTS`

**Problem**: Barcodes show as scientific notation in Excel
- **Solution**: The app handles this automatically - barcodes are always read as strings

**Problem**: Recheck doesn't fix missing items
- **Solution**: Ensure the source images actually exist and paths are correct

---

## 📁 Output Structure

After processing, find your files in:
```
OUTPUT/
└── PAGE-1/
    ├── PAGE-1_manifest.json      ← Tracks all files
    ├── PAGE-1_InDesign.txt        ← Import into InDesign
    ├── 1234567890.jpg             ← Copied product images
    ├── coca_cola.jpg
    └── ...
```

---

## 💡 Pro Tips

1. **Use Recheck**: If images are missing, fix the source paths and click Recheck - it won't create duplicates
2. **Copy Names/Barcodes**: Use the 📋 Copy buttons to search for images manually
3. **Check Candidates**: The system suggests candidates based on heuristics - review them carefully
4. **Test First**: Run with a small Excel file first to verify your configuration

---

For detailed documentation, see [README.md](README.md)
