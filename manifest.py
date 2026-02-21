"""
Manifest module for tracking copied files and preventing duplicates.
Manifest is the authoritative source for what exists in each page.
"""
import os
import json
import logging
from pathlib import Path
from normalization import normalize_barcode, make_safe_filename

logger = logging.getLogger(__name__)


class PageManifest:
    """Manages manifest for a single page."""
    
    def __init__(self, output_dir, page_number):
        """
        Initialize page manifest.
        
        Args:
            output_dir: Base output directory
            page_number: Page number
        """
        self.output_dir = Path(output_dir)
        self.page_number = page_number
        self.page_dir = self.output_dir / f"PAGE-{page_number}"
        self.manifest_path = self.page_dir / f"PAGE-{page_number}_manifest.json"
        self.data = {}
        self._load()
    
    def _load(self):
        """Load manifest from disk if it exists."""
        if self.manifest_path.exists():
            try:
                with open(self.manifest_path, 'r', encoding='utf-8') as f:
                    self.data = json.load(f)
                logger.info(f"Loaded manifest for PAGE-{self.page_number}: {len(self.data)} entries")
            except Exception as e:
                logger.error(f"Error loading manifest: {e}")
                self.data = {}
        else:
            self.data = {}
    
    def _save(self):
        """Save manifest to disk."""
        try:
            # Ensure page directory exists
            self.page_dir.mkdir(parents=True, exist_ok=True)
            
            with open(self.manifest_path, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            logger.debug(f"Saved manifest for PAGE-{self.page_number}")
        except Exception as e:
            logger.error(f"Error saving manifest: {e}")
    
    def _make_manifest_key(self, product_name, barcode, page_index):
        """
        Create manifest key for a product.
        
        Key format:
        - If barcode exists: barcode digits
        - If no barcode: safe_filename_pageindex
        
        Args:
            product_name: Product name
            barcode: Barcode (can be empty)
            page_index: Index within page
            
        Returns:
            Manifest key string
        """
        norm_barcode = normalize_barcode(barcode)
        if norm_barcode:
            return norm_barcode
        else:
            safe_name = make_safe_filename(product_name)
            return f"{safe_name}_{page_index}"
    
    def get_existing_file(self, product_name, barcode, page_index):
        """
        Get existing file path from manifest.
        
        Args:
            product_name: Product name
            barcode: Barcode
            page_index: Index within page
            
        Returns:
            Existing file path or None
        """
        key = self._make_manifest_key(product_name, barcode, page_index)
        entry = self.data.get(key)
        
        if entry:
            filepath = entry.get('file_path')
            # Verify file still exists
            if filepath and os.path.exists(filepath):
                logger.debug(f"Found existing file in manifest: {filepath}")
                return filepath
            else:
                logger.warning(f"Manifest entry exists but file missing: {filepath}")
                return None
        
        return None
    
    def add_entry(self, product_name, barcode, page_index, source_path, dest_path, 
                  cutting_price, offer_price):
        """
        Add entry to manifest.
        
        Args:
            product_name: Product name
            barcode: Barcode
            page_index: Index within page
            source_path: Source image path
            dest_path: Destination image path
            cutting_price: Cutting price
            offer_price: Offer price
        """
        key = self._make_manifest_key(product_name, barcode, page_index)
        
        self.data[key] = {
            'product_name': product_name,
            'barcode': barcode,
            'page_index': page_index,
            'source_path': source_path,
            'file_path': dest_path,
            'cutting_price': cutting_price,
            'offer_price': offer_price
        }
        
        self._save()
        logger.debug(f"Added manifest entry: {key} -> {dest_path}")
    
    def update_entry_path(self, product_name, barcode, page_index, new_path):
        """
        Update file path for existing entry (used during recheck).
        
        Args:
            product_name: Product name
            barcode: Barcode
            page_index: Index within page
            new_path: New file path
        """
        key = self._make_manifest_key(product_name, barcode, page_index)
        
        if key in self.data:
            old_path = self.data[key].get('file_path')
            self.data[key]['file_path'] = new_path
            self._save()
            logger.info(f"Updated manifest entry: {key} from {old_path} to {new_path}")
        else:
            logger.warning(f"Attempted to update non-existent manifest entry: {key}")
    
    def get_all_entries(self):
        """Get all manifest entries."""
        return self.data
    
    def entry_exists(self, product_name, barcode, page_index):
        """
        Check if entry exists in manifest.
        
        Args:
            product_name: Product name
            barcode: Barcode
            page_index: Index within page
            
        Returns:
            True if entry exists
        """
        key = self._make_manifest_key(product_name, barcode, page_index)
        return key in self.data


class ManifestManager:
    """Manages manifests for all pages."""
    
    def __init__(self, output_dir):
        """
        Initialize manifest manager.
        
        Args:
            output_dir: Base output directory
        """
        self.output_dir = output_dir
        self.manifests = {}  # page_number -> PageManifest
    
    def get_manifest(self, page_number):
        """
        Get or create manifest for a page.
        
        Args:
            page_number: Page number
            
        Returns:
            PageManifest instance
        """
        if page_number not in self.manifests:
            self.manifests[page_number] = PageManifest(self.output_dir, page_number)
        return self.manifests[page_number]
