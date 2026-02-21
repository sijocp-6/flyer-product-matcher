"""
InDesign output module for generating UTF-16 LE text files.
Creates properly formatted InDesign import files.
"""
import os
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class InDesignOutputGenerator:
    """Generates InDesign-compatible text files."""
    
    HEADER = "in\tnr\tof\t@image"
    
    def __init__(self, output_dir):
        """
        Initialize InDesign output generator.
        
        Args:
            output_dir: Base output directory
        """
        self.output_dir = Path(output_dir)
    
    def generate_indesign_file(self, page_number, products, manifest):
        """
        Generate InDesign text file for a page.
        
        FORMAT:
        - UTF-16 LE with BOM
        - Line endings: \r\n (Windows)
        - Tab-separated values
        - Header: in\tnr\tof\t@image
        - Full Windows image paths
        
        Args:
            page_number: Page number
            products: List of product dicts
            manifest: PageManifest instance
            
        Returns:
            Path to generated file or None if error
        """
        try:
            page_dir = self.output_dir / f"PAGE-{page_number}"
            page_dir.mkdir(parents=True, exist_ok=True)
            
            output_file = page_dir / f"PAGE-{page_number}_InDesign.txt"
            
            # Build content
            lines = [self.HEADER]
            
            manifest_entries = manifest.get_all_entries()
            
            for idx, product in enumerate(products):
                product_name = product.get('product_name', '')
                barcode = product.get('barcode', '')
                cutting_price = product.get('cutting_price', '')
                offer_price = product.get('offer_price', '')
                
                # Get image path from manifest
                existing_file = manifest.get_existing_file(product_name, barcode, idx)
                
                if existing_file:
                    # Convert to full Windows path
                    image_path = os.path.abspath(existing_file)
                else:
                    # No image - leave empty
                    image_path = ''
                
                # Format line: product_name \t cutting_price \t offer_price \t image_path
                line = f"{product_name}\t{cutting_price}\t{offer_price}\t{image_path}"
                lines.append(line)
            
            # Join with Windows line endings
            content = '\r\n'.join(lines)
            
            # Write as UTF-16 LE with BOM
            with open(output_file, 'w', encoding='utf-16-le') as f:
                # Write BOM manually
                f.write('\ufeff')
                f.write(content)
            
            logger.info(f"Generated InDesign file: {output_file}")
            return str(output_file)
            
        except Exception as e:
            logger.error(f"Error generating InDesign file: {e}")
            return None
    
    def generate_all_indesign_files(self, page_products_map, manifest_manager):
        """
        Generate InDesign files for all pages.
        
        Args:
            page_products_map: Dict of page_number -> list of products
            manifest_manager: ManifestManager instance
            
        Returns:
            Dict of page_number -> output file path
        """
        results = {}
        
        for page_number, products in page_products_map.items():
            manifest = manifest_manager.get_manifest(page_number)
            output_file = self.generate_indesign_file(page_number, products, manifest)
            if output_file:
                results[page_number] = output_file
        
        logger.info(f"Generated {len(results)} InDesign files")
        return results
