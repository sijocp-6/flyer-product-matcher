"""
Excel handler module for reading Excel files with barcode safety.
Ensures barcodes are always treated as strings, never floats.
"""
import logging
import openpyxl
from openpyxl import load_workbook
from normalization import normalize_barcode

logger = logging.getLogger(__name__)


class ExcelHandler:
    """Handles Excel file reading with strict barcode string handling."""
    
    REQUIRED_COLUMNS = ['BARCODE', 'PAGE', 'PRODUCT NAME', 'CUTTING PRICE', 'OFFER PRICE']
    
    def __init__(self, filepath):
        """
        Initialize Excel handler.
        
        Args:
            filepath: Path to Excel file
        """
        self.filepath = filepath
        self.workbook = None
        self.worksheet = None
    
    def load(self):
        """
        Load Excel file.
        
        Returns:
            True if successful, False otherwise
        """
        try:
            # Load workbook with data_only=True to get calculated values
            self.workbook = load_workbook(
                filename=self.filepath,
                data_only=True,
                read_only=False  # Need write access to format cells
            )
            self.worksheet = self.workbook.active
            logger.info(f"Loaded Excel file: {self.filepath}")
            return True
        except Exception as e:
            logger.error(f"Error loading Excel file: {e}")
            return False
    
    def validate_columns(self):
        """
        Validate that required columns exist (case-insensitive).
        
        Returns:
            dict with:
                - valid: True/False
                - missing: List of missing column names
                - column_map: Dict mapping required -> actual column names
        """
        if not self.worksheet:
            return {'valid': False, 'missing': self.REQUIRED_COLUMNS}
        
        # Get header row (assume first row)
        header_row = list(self.worksheet.iter_rows(min_row=1, max_row=1, values_only=True))[0]
        header_lower = [str(cell).strip().lower() if cell else '' for cell in header_row]
        
        column_map = {}
        missing = []
        
        for required in self.REQUIRED_COLUMNS:
            required_lower = required.lower()
            found = False
            for idx, header in enumerate(header_lower):
                if header == required_lower:
                    column_map[required] = header_row[idx]
                    found = True
                    break
            if not found:
                missing.append(required)
        
        result = {
            'valid': len(missing) == 0,
            'missing': missing,
            'column_map': column_map
        }
        
        if result['valid']:
            logger.info(f"Column validation passed: {column_map}")
        else:
            logger.error(f"Column validation failed. Missing: {missing}")
        
        return result
    
    def read_products(self):
        """
        Read products from Excel.
        
        CRITICAL BARCODE HANDLING:
        - Treat BARCODE column as string always
        - Never allow float conversion
        - Fix scientific notation
        - Strip trailing .0
        - Return digits-only or empty string
        
        Returns:
            List of product dicts with keys:
                - page: Page number
                - product_name: Product name
                - barcode: Barcode (string, digits-only or empty)
                - cutting_price: Cutting price
                - offer_price: Offer price
                - row_number: Excel row number (for debugging)
        """
        if not self.worksheet:
            logger.error("Worksheet not loaded")
            return []
        
        # Validate columns
        validation = self.validate_columns()
        if not validation['valid']:
            logger.error(f"Cannot read products, missing columns: {validation['missing']}")
            return []
        
        column_map = validation['column_map']
        
        # Get header row to find column indices
        header_row = list(self.worksheet.iter_rows(min_row=1, max_row=1, values_only=True))[0]
        
        # Create column index map
        col_indices = {}
        for required, actual in column_map.items():
            for idx, header in enumerate(header_row):
                if str(header).strip().lower() == actual.strip().lower():
                    col_indices[required] = idx
                    break
        
        products = []
        
        # Read data rows (starting from row 2)
        for row_idx, row in enumerate(self.worksheet.iter_rows(min_row=2, values_only=True), start=2):
            # Skip empty rows
            if not any(row):
                continue
            
            try:
                # Extract values using column indices
                page = row[col_indices['PAGE']]
                product_name = row[col_indices['PRODUCT NAME']]
                barcode_raw = row[col_indices['BARCODE']]
                cutting_price_cell = self.worksheet.cell(row=row_idx, column=col_indices['CUTTING PRICE']+1)
                offer_price_cell = self.worksheet.cell(row=row_idx, column=col_indices['OFFER PRICE']+1)
                
                # Get formatted values for prices to preserve decimal formatting
                cutting_price = self._get_formatted_cell_value(cutting_price_cell)
                offer_price = self._get_formatted_cell_value(offer_price_cell)
                
                # Skip if essential fields are empty
                if not page or not product_name:
                    logger.debug(f"Skipping row {row_idx}: missing page or product name")
                    continue
                
                # Normalize barcode (CRITICAL: always treat as string)
                barcode = normalize_barcode(barcode_raw)
                
                product = {
                    'page': int(page) if page else 0,
                    'product_name': str(product_name).strip() if product_name else '',
                    'barcode': barcode,
                    'cutting_price': str(cutting_price).strip() if cutting_price else '',
                    'offer_price': str(offer_price).strip() if offer_price else '',
                    'row_number': row_idx
                }
                
                products.append(product)
                
            except Exception as e:
                logger.error(f"Error reading row {row_idx}: {e}")
                continue
        
        logger.info(f"Read {len(products)} products from Excel")
        return products
    
    def get_unique_pages(self, products):
        """
        Get unique page numbers from products.
        
        Args:
            products: List of product dicts
            
        Returns:
            Sorted list of unique page numbers
        """
        pages = set()
        for product in products:
            page = product.get('page')
            if page:
                pages.add(page)
        
        return sorted(list(pages))
    
    def _get_formatted_cell_value(self, cell):
        """
        Get cell value preserving formatting, especially for numbers.
        
        Args:
            cell: OpenPyXL cell object
            
        Returns:
            Formatted string value
        """
        if cell.value is None:
            return ''
        
        # For numeric values with formatting, try to preserve the format
        if isinstance(cell.value, (int, float)) and cell.number_format and cell.number_format != 'General':
            try:
                # Handle common number formats
                if '#' in cell.number_format or '0' in cell.number_format:
                    import re
                    
                    # Simple approach: count decimal places in format
                    format_str = cell.number_format
                    decimal_places = 0
                    
                    # Look for patterns like 0.00, #.##, etc.
                    match = re.search(r'\.(0+)', format_str)
                    if match:
                        decimal_places = len(match.group(1))
                    
                    # Format the number with appropriate decimal places
                    if decimal_places > 0:
                        return f"{cell.value:.{decimal_places}f}"
                    else:
                        # No decimals, but might be formatted as integer
                        return str(int(cell.value))
            except Exception:
                # If formatting fails, fall back to simple string conversion
                pass
        
        # Default: convert to string
        return str(cell.value).strip()
    
    def get_products_by_page(self, products, page_number):
        """
        Get products for a specific page.
        
        Args:
            products: List of product dicts
            page_number: Page number
            
        Returns:
            List of products for the page
        """
        return [p for p in products if p.get('page') == page_number]
    
    def get_page_preview(self, products, page_number, limit=3):
        """
        Get preview of products for a page.
        
        Args:
            products: List of product dicts
            page_number: Page number
            limit: Number of products to return
            
        Returns:
            List of first N products for the page
        """
        page_products = self.get_products_by_page(products, page_number)
        return page_products[:limit]
    
    def close(self):
        """Close the workbook."""
        if self.workbook:
            self.workbook.close()
            logger.debug("Closed Excel workbook")
