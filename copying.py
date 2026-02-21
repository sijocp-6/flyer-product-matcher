"""
Copying module for idempotent file copying with duplicate prevention.
Uses manifest to ensure no duplicates are created.
"""
import os
import shutil
import logging
from pathlib import Path
from normalization import make_safe_filename, normalize_barcode

logger = logging.getLogger(__name__)


class FileCopier:
    """Handles idempotent file copying with duplicate prevention."""
    
    def __init__(self, manifest_manager):
        """
        Initialize file copier.
        
        Args:
            manifest_manager: ManifestManager instance
        """
        self.manifest_manager = manifest_manager
    
    def copy_product_image(self, page_number, page_index, product_name, barcode, 
                          source_path, cutting_price, offer_price):
        """
        Copy product image to page directory.
        
        DUPLICATE PREVENTION RULES:
        1. Check manifest for existing file
        2. If barcode exists: reuse existing page file with same barcode
        3. If no barcode: reuse existing file with same safe name
        4. Never overwrite
        5. Create unique filename if necessary
        
        Args:
            page_number: Page number
            page_index: Index of product within page
            product_name: Product name
            barcode: Barcode
            source_path: Source image file path
            cutting_price: Cutting price
            offer_price: Offer price
            
        Returns:
            dict with:
                - success: True/False
                - dest_path: Destination path (if successful)
                - reused: True if existing file was reused
                - error: Error message (if failed)
        """
        manifest = self.manifest_manager.get_manifest(page_number)
        
        # Check if entry already exists in manifest
        existing_file = manifest.get_existing_file(product_name, barcode, page_index)
        if existing_file and os.path.exists(existing_file):
            logger.info(f"Reusing existing file from manifest: {existing_file}")
            return {
                'success': True,
                'dest_path': existing_file,
                'reused': True
            }
        
        # Need to copy file
        try:
            # Create page directory
            page_dir = Path(self.manifest_manager.output_dir) / f"PAGE-{page_number}"
            page_dir.mkdir(parents=True, exist_ok=True)
            
            # Determine destination filename
            dest_filename = self._generate_dest_filename(
                page_dir, product_name, barcode, source_path
            )
            dest_path = page_dir / dest_filename
            
            # Copy file (never overwrite)
            if dest_path.exists():
                logger.info(f"File already exists, reusing: {dest_path}")
                reused = True
            else:
                shutil.copy2(source_path, dest_path)
                logger.info(f"Copied: {source_path} -> {dest_path}")
                reused = False
            
            # Add to manifest
            manifest.add_entry(
                product_name=product_name,
                barcode=barcode,
                page_index=page_index,
                source_path=source_path,
                dest_path=str(dest_path),
                cutting_price=cutting_price,
                offer_price=offer_price
            )
            
            return {
                'success': True,
                'dest_path': str(dest_path),
                'reused': reused
            }
            
        except Exception as e:
            logger.error(f"Error copying file: {e}")
            return {
                'success': False,
                'error': str(e)
            }
    
    def _generate_dest_filename(self, page_dir, product_name, barcode, source_path):
        """
        Generate destination filename.
        
        Priority:
        1. Use barcode if available
        2. Use safe product name
        3. Append counter if filename collision
        
        Args:
            page_dir: Page directory path
            product_name: Product name
            barcode: Barcode
            source_path: Source file path
            
        Returns:
            Destination filename
        """
        # Get source extension
        ext = os.path.splitext(source_path)[1]
        
        # Determine base name
        norm_barcode = normalize_barcode(barcode)
        if norm_barcode:
            base_name = norm_barcode
        else:
            base_name = make_safe_filename(product_name)
        
        # Try base name first
        filename = f"{base_name}{ext}"
        if not (page_dir / filename).exists():
            return filename
        
        # If exists, append counter
        counter = 1
        while True:
            filename = f"{base_name}_{counter}{ext}"
            if not (page_dir / filename).exists():
                return filename
            counter += 1
            if counter > 1000:  # Safety limit
                raise Exception("Too many filename collisions")
    
    def recheck_and_repair(self, page_number, products):
        """
        Recheck and repair missing files for a page.
        
        IDEMPOTENT RULES:
        1. Repair missing paths
        2. Reuse existing page files
        3. Copy only if truly missing
        4. Multiple recheck calls must not change output
        
        Args:
            page_number: Page number
            products: List of product dicts with matched files
            
        Returns:
            dict with repair statistics
        """
        manifest = self.manifest_manager.get_manifest(page_number)
        stats = {
            'checked': 0,
            'already_ok': 0,
            'repaired': 0,
            'failed': 0
        }
        
        for idx, product in enumerate(products):
            stats['checked'] += 1
            
            product_name = product.get('product_name', '')
            barcode = product.get('barcode', '')
            source_path = product.get('matched_file')
            cutting_price = product.get('cutting_price', '')
            offer_price = product.get('offer_price', '')
            
            if not source_path:
                logger.debug(f"Product {idx} has no matched file, skipping")
                stats['failed'] += 1
                continue
            
            # Check if file exists in manifest and on disk
            existing_file = manifest.get_existing_file(product_name, barcode, idx)
            
            if existing_file and os.path.exists(existing_file):
                logger.debug(f"Product {idx} file already OK: {existing_file}")
                stats['already_ok'] += 1
                continue
            
            # Need to repair - copy file
            result = self.copy_product_image(
                page_number=page_number,
                page_index=idx,
                product_name=product_name,
                barcode=barcode,
                source_path=source_path,
                cutting_price=cutting_price,
                offer_price=offer_price
            )
            
            if result['success']:
                logger.info(f"Repaired product {idx}: {result['dest_path']}")
                stats['repaired'] += 1
            else:
                logger.error(f"Failed to repair product {idx}: {result.get('error')}")
                stats['failed'] += 1
        
        logger.info(f"Recheck completed for PAGE-{page_number}: {stats}")
        return stats
