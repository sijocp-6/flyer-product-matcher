"""
Matching module for strict product-to-image matching.
Implements barcode-first logic with no fuzzy auto-accepts.
"""
import os
import logging
from normalization import normalize_barcode, get_barcode_variants
from indexing import IndexManager

logger = logging.getLogger(__name__)


class ProductMatcher:
    """Handles strict matching of products to images."""
    
    def __init__(self, index_manager):
        """
        Initialize matcher.
        
        Args:
            index_manager: IndexManager instance
        """
        self.index_manager = index_manager
    
    def match_product(self, product_name, barcode, category, barcode_first=None):
        """
        Match a product to image files.
        
        STRICT MATCHING RULES:
        1. Search ONLY within selected category
        2. If barcode exists and barcode-first:
           a. Exact digits match
           b. Leading-zero variants
           c. Fallback to exact normalized name match
        3. Else: exact normalized name match
        4. No fuzzy auto-accepts
        
        Args:
            product_name: Product name
            barcode: Barcode (can be empty)
            category: Category to search in
            barcode_first: Override barcode-first setting (optional)
            
        Returns:
            dict with:
                - exact_match: file path or None
                - candidates: list of candidate file paths
                - match_type: 'exact_barcode', 'exact_name', 'candidates', or 'none'
        """
        result = {
            'exact_match': None,
            'candidates': [],
            'match_type': 'none'
        }
        
        # Get category index
        try:
            index = self.index_manager.get_index(category)
        except Exception as e:
            logger.error(f"Failed to get index for category '{category}': {e}")
            return result
        
        # Normalize inputs
        norm_barcode = normalize_barcode(barcode)
        
        # Determine if barcode-first
        if barcode_first is None:
            barcode_first = self.index_manager.is_barcode_first_category(category)
        
        logger.info(f"Matching product: name='{product_name}', barcode='{norm_barcode}', "
                   f"category='{category}', barcode_first={barcode_first}")
        
        # If barcode exists and barcode-first enabled
        if norm_barcode and barcode_first:
            result = self._match_by_barcode(index, norm_barcode, product_name)
        else:
            # Match by name
            result = self._match_by_name(index, product_name, norm_barcode)
        
        return result
    
    def match_product_multi_category(self, product_name, barcode, categories, barcode_first=None):
        """
        Match a product across multiple categories.
        Tries each category in order until a match is found.
        
        Args:
            product_name: Product name
            barcode: Barcode (can be empty)
            categories: List of categories to search in (order matters)
            barcode_first: Override barcode-first setting (optional)
            
        Returns:
            dict with:
                - exact_match: file path or None
                - candidates: list of candidate file paths
                - match_type: 'exact_barcode', 'exact_name', 'candidates', or 'none'
                - matched_category: which category provided the match (or None)
        """
        result = {
            'exact_match': None,
            'candidates': [],
            'match_type': 'none',
            'matched_category': None
        }
        
        # If only one category, use standard matching
        if len(categories) == 1:
            single_result = self.match_product(product_name, barcode, categories[0], barcode_first)
            result.update(single_result)
            result['matched_category'] = categories[0] if single_result['exact_match'] else None
            return result
        
        # Try each category in order
        all_candidates = []
        for category in categories:
            cat_result = self.match_product(product_name, barcode, category, barcode_first)
            
            # If we found an exact match, return immediately
            if cat_result['exact_match']:
                result['exact_match'] = cat_result['exact_match']
                result['match_type'] = cat_result['match_type']
                result['matched_category'] = category
                logger.info(f"Multi-category match found in '{category}': {cat_result['exact_match']}")
                return result
            
            # Collect candidates from all categories
            if cat_result.get('candidates'):
                all_candidates.extend(cat_result['candidates'])
        
        # No exact match found, but return all candidates
        if all_candidates:
            # Remove duplicates while preserving order
            seen = set()
            unique_candidates = []
            for filepath in all_candidates:
                if filepath not in seen:
                    seen.add(filepath)
                    unique_candidates.append(filepath)
            result['candidates'] = unique_candidates[:20]
        
        logger.info(f"No exact match found in any category: {categories}")
        return result
    
    def _match_by_barcode(self, index, barcode, product_name):
        """
        Match by barcode with fallback to name.
        
        Priority:
        1. Exact barcode match
        2. Leading-zero variants
        3. Fallback to exact name match
        """
        result = {
            'exact_match': None,
            'candidates': [],
            'match_type': 'none'
        }
        
        # 1. Exact barcode match
        exact_matches = index.find_by_barcode(barcode)
        if exact_matches:
            best = self._select_best_file(exact_matches)
            result['exact_match'] = best
            result['match_type'] = 'exact_barcode'
            logger.info(f"Exact barcode match found: {best}")
            return result
        
        # 2. Leading-zero variants
        if self.index_manager.get_leading_zero_variants_enabled():
            variants = get_barcode_variants(barcode)
            for variant in variants:
                if variant == barcode:
                    continue  # Already checked
                matches = index.find_by_barcode(variant)
                if matches:
                    best = self._select_best_file(matches)
                    result['exact_match'] = best
                    result['match_type'] = 'exact_barcode'
                    logger.info(f"Barcode variant match found: {best} (variant: {variant})")
                    return result
        
        # 3. Fallback to exact name match if barcode not found
        name_matches = index.find_by_name(product_name)
        if name_matches:
            best = self._select_best_file(name_matches)
            result['exact_match'] = best
            result['match_type'] = 'exact_name'
            logger.info(f"Barcode not found, matched by name: {best}")
            return result
        
        # 4. No exact match found
        logger.info(f"No match found for barcode '{barcode}' or name '{product_name}'")
        return result
    
    def _match_by_name(self, index, product_name, barcode):
        """
        Match by exact normalized name.
        
        No fuzzy matching - exact match only.
        """
        result = {
            'exact_match': None,
            'candidates': [],
            'match_type': 'none'
        }
        
        # Exact name match
        exact_matches = index.find_by_name(product_name)
        if exact_matches:
            best = self._select_best_file(exact_matches)
            result['exact_match'] = best
            result['match_type'] = 'exact_name'
            logger.info(f"Exact name match found: {best}")
        else:
            logger.info(f"No exact name match for '{product_name}'")
        
        return result
    
    def _select_best_file(self, file_paths):
        """
        Select best file from multiple matches based on extension priority.
        
        Args:
            file_paths: List of file paths
            
        Returns:
            Best file path
        """
        if not file_paths:
            return None
        
        if len(file_paths) == 1:
            return file_paths[0]
        
        # Get extension priority
        ext_priority = self.index_manager.get_ext_priority()
        ext_priority_lower = [ext.lower() for ext in ext_priority]
        
        # Sort by extension priority
        def get_priority(filepath):
            ext = os.path.splitext(filepath)[1].lower()
            try:
                return ext_priority_lower.index(ext)
            except ValueError:
                return len(ext_priority_lower)  # Unknown extensions go last
        
        sorted_files = sorted(file_paths, key=get_priority)
        best = sorted_files[0]
        
        logger.debug(f"Selected best file from {len(file_paths)} matches: {best}")
        return best
    
    def find_candidates_for_manual_review(self, product_name, barcode, category):
        """
        Find candidate images for manual review (for missing items).
        
        This is used when no exact match is found.
        Returns candidates based on heuristics.
        
        Args:
            product_name: Product name
            barcode: Barcode
            category: Category
            
        Returns:
            List of candidate file paths
        """
        try:
            index = self.index_manager.get_index(category)
        except Exception as e:
            logger.error(f"Failed to get index for category '{category}': {e}")
            return []
        
        candidates = []
        
        # Try barcode-based search
        norm_barcode = normalize_barcode(barcode)
        if norm_barcode:
            # Try exact barcode
            barcode_matches = index.find_by_barcode(norm_barcode)
            candidates.extend(barcode_matches)
            
            # Try variants
            if self.index_manager.get_leading_zero_variants_enabled():
                variants = get_barcode_variants(norm_barcode)
                for variant in variants:
                    if variant != norm_barcode:
                        variant_matches = index.find_by_barcode(variant)
                        candidates.extend(variant_matches)
        
        # Try name-based search
        name_matches = index.find_by_name(product_name)
        candidates.extend(name_matches)
        
        # Remove duplicates while preserving order
        seen = set()
        unique_candidates = []
        for filepath in candidates:
            if filepath not in seen:
                seen.add(filepath)
                unique_candidates.append(filepath)
        
        # Limit to reasonable number
        return unique_candidates[:20]
    
    def find_candidates_for_manual_review_multi_category(self, product_name, barcode, categories):
        """
        Find candidate images for manual review across multiple categories.
        
        Args:
            product_name: Product name
            barcode: Barcode
            categories: List of categories to search
            
        Returns:
            List of candidate file paths
        """
        all_candidates = []
        
        # Collect candidates from all categories
        for category in categories:
            cat_candidates = self.find_candidates_for_manual_review(product_name, barcode, category)
            all_candidates.extend(cat_candidates)
        
        # Remove duplicates while preserving order
        seen = set()
        unique_candidates = []
        for filepath in all_candidates:
            if filepath not in seen:
                seen.add(filepath)
                unique_candidates.append(filepath)
        
        # Limit to reasonable number
        return unique_candidates[:20]
