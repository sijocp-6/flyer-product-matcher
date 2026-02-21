"""
Indexing module for category-based image file indexing.
Builds name_index and barcode_index per category with strict recursion rules.
"""
import os
import json
import logging
from pathlib import Path
from normalization import normalize_text, normalize_barcode

logger = logging.getLogger(__name__)


def load_config():
    """Load configuration from config/categories.json"""
    config_path = Path(__file__).parent / 'config' / 'categories.json'
    with open(config_path, 'r', encoding='utf-8') as f:
        return json.load(f)


class CategoryIndex:
    """Index for a single category with name and barcode lookups."""
    
    def __init__(self, category_name, config):
        self.category = category_name
        self.config = config
        self.name_index = {}  # normalized_stem -> [file_paths]
        self.barcode_index = {}  # barcode_digits -> [file_paths]
        self._build_index()
    
    def _is_recursive(self):
        """Check if this category should be indexed recursively."""
        nonrecursive = self.config.get('CATEGORY_NONRECURSIVE', [])
        return self.category not in nonrecursive
    
    def _get_allowed_extensions(self):
        """Get allowed extensions for this category."""
        category_exts = self.config.get('CATEGORY_ALLOWED_EXTS', {})
        if self.category in category_exts:
            return set(ext.lower() for ext in category_exts[self.category])
        return set(ext.lower() for ext in self.config.get('VALID_EXTS', []))
    
    def _get_source_folders(self):
        """Get source folders for this category."""
        source_folders = self.config.get('SOURCE_FOLDERS', {})
        return source_folders.get(self.category, [])
    
    def _build_index(self):
        """Build the index for this category."""
        folders = self._get_source_folders()
        if not folders:
            logger.warning(f"No source folders defined for category '{self.category}'")
            return
        
        recursive = self._is_recursive()
        allowed_exts = self._get_allowed_extensions()
        
        logger.info(f"Indexing category '{self.category}': recursive={recursive}, "
                   f"folders={len(folders)}, exts={allowed_exts}")
        
        for folder in folders:
            if not os.path.exists(folder):
                logger.warning(f"Source folder does not exist: {folder}")
                continue
            
            self._index_folder(folder, recursive, allowed_exts)
        
        logger.info(f"Category '{self.category}' indexed: "
                   f"{len(self.name_index)} names, {len(self.barcode_index)} barcodes")
    
    def _index_folder(self, folder, recursive, allowed_exts):
        """Index a single folder."""
        try:
            if recursive:
                # Recursive indexing
                for root, dirs, files in os.walk(folder):
                    self._index_files(root, files, allowed_exts)
            else:
                # Non-recursive - only immediate files
                files = [f for f in os.listdir(folder) 
                        if os.path.isfile(os.path.join(folder, f))]
                self._index_files(folder, files, allowed_exts)
        except Exception as e:
            logger.error(f"Error indexing folder {folder}: {e}")
    
    def _index_files(self, folder, files, allowed_exts):
        """Index files in a folder."""
        for filename in files:
            filepath = os.path.join(folder, filename)
            
            # Check extension
            ext = os.path.splitext(filename)[1].lower()
            if ext not in allowed_exts:
                continue
            
            # Get stem (filename without extension)
            stem = os.path.splitext(filename)[0]
            
            # Index by normalized name
            normalized_name = normalize_text(stem)
            if normalized_name:
                if normalized_name not in self.name_index:
                    self.name_index[normalized_name] = []
                self.name_index[normalized_name].append(filepath)
            
            # Index by barcode if stem contains digits
            barcode = normalize_barcode(stem)
            if barcode:
                if barcode not in self.barcode_index:
                    self.barcode_index[barcode] = []
                self.barcode_index[barcode].append(filepath)
    
    def find_by_name(self, product_name):
        """
        Find files by normalized product name.
        
        Args:
            product_name: Product name to search for
            
        Returns:
            List of file paths (exact matches only)
        """
        normalized = normalize_text(product_name)
        return self.name_index.get(normalized, [])
    
    def find_by_barcode(self, barcode):
        """
        Find files by barcode.
        
        Args:
            barcode: Barcode string to search for
            
        Returns:
            List of file paths (exact matches only)
        """
        normalized = normalize_barcode(barcode)
        return self.barcode_index.get(normalized, [])


class IndexManager:
    """Manages indexes for all categories."""
    
    def __init__(self):
        self.config = load_config()
        self.indexes = {}  # category -> CategoryIndex
    
    def get_index(self, category):
        """
        Get or create index for a category.
        
        Args:
            category: Category name
            
        Returns:
            CategoryIndex instance
        """
        if category not in self.indexes:
            logger.info(f"Creating index for category: {category}")
            self.indexes[category] = CategoryIndex(category, self.config)
        return self.indexes[category]
    
    def get_categories(self):
        """Get list of available categories from config."""
        return list(self.config.get('SOURCE_FOLDERS', {}).keys())
    
    def get_ext_priority(self):
        """Get extension priority list from config."""
        return self.config.get('EXT_PRIORITY', [])
    
    def is_barcode_first_category(self, category):
        """Check if category uses barcode-first matching."""
        barcode_first = self.config.get('BARCODE_FIRST_CATEGORIES', [])
        return category in barcode_first
    
    def get_leading_zero_variants_enabled(self):
        """Check if leading zero variants are enabled."""
        return self.config.get('LEADING_ZERO_VARIANTS', True)
