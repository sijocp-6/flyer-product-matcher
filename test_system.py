"""
Comprehensive test suite for Flyer Product Matching System.
Tests normalization, barcode handling, matching, and recheck idempotency.
"""
import pytest
import os
import tempfile
import shutil
from pathlib import Path

from normalization import normalize_text, normalize_barcode, get_barcode_variants, make_safe_filename
from indexing import CategoryIndex, IndexManager
from matching import ProductMatcher
from manifest import PageManifest, ManifestManager
from copying import FileCopier


class TestNormalization:
    """Test normalization functions."""
    
    def test_normalize_text_basic(self):
        """Test basic text normalization."""
        assert normalize_text("Hello World") == "hello world"
        assert normalize_text("  HELLO  WORLD  ") == "hello world"
    
    def test_normalize_text_symbols(self):
        """Test symbol replacement."""
        text = "Coca-Cola® 500ml (Regular)"
        result = normalize_text(text)
        assert "®" not in result
        assert "(" not in result
        assert ")" not in result
        assert "coca cola 500ml regular" == result
    
    def test_normalize_text_special_chars(self):
        """Test special character handling."""
        assert normalize_text("Test's Product") == "test s product"
        assert normalize_text("Price: $5.99") == "price 5 99"
        assert normalize_text("A/B Testing") == "a b testing"
    
    def test_normalize_barcode_digits(self):
        """Test barcode normalization to digits-only."""
        assert normalize_barcode("123456") == "123456"
        assert normalize_barcode(123456) == "123456"
        assert normalize_barcode("123456.0") == "123456"
    
    def test_normalize_barcode_float_safety(self):
        """Test barcode safety from float conversion."""
        # Simulate Excel float conversion
        assert normalize_barcode("1234567890.0") == "1234567890"
        assert normalize_barcode(1234567890.0) == "1234567890"
    
    def test_normalize_barcode_empty(self):
        """Test empty barcode handling."""
        assert normalize_barcode("") == ""
        assert normalize_barcode(None) == ""
        assert normalize_barcode("   ") == ""
    
    def test_normalize_barcode_mixed(self):
        """Test barcode with mixed characters."""
        assert normalize_barcode("ABC123XYZ") == "123"
        assert normalize_barcode("12-34-56") == "123456"
    
    def test_barcode_variants(self):
        """Test leading-zero variant generation."""
        variants = get_barcode_variants("123")
        assert "123" in variants
        assert "0123" in variants
        assert "00123" in variants
        
        variants = get_barcode_variants("0456")
        assert "456" in variants
        assert "0456" in variants
        assert "00456" in variants
    
    def test_barcode_variants_zero(self):
        """Test variants for zero."""
        variants = get_barcode_variants("0")
        assert "0" in variants
        assert len(variants) == 1
    
    def test_make_safe_filename(self):
        """Test safe filename generation."""
        assert make_safe_filename("Test Product") == "Test_Product"
        assert make_safe_filename("File/Name:Test") == "File_Name_Test"
        assert "/" not in make_safe_filename("A/B/C")
        assert ":" not in make_safe_filename("A:B:C")


class TestIndexing:
    """Test category indexing."""
    
    @pytest.fixture
    def temp_image_dir(self):
        """Create temporary image directory."""
        temp_dir = tempfile.mkdtemp()
        
        # Create test images
        test_files = [
            "coca_cola.jpg",
            "pepsi.jpg",
            "123456.jpg",
            "789012.png",
            "apple_juice.tif"
        ]
        
        for filename in test_files:
            filepath = os.path.join(temp_dir, filename)
            Path(filepath).touch()
        
        yield temp_dir
        
        # Cleanup
        shutil.rmtree(temp_dir)
    
    def test_category_index_name_search(self, temp_image_dir):
        """Test name-based indexing."""
        config = {
            'SOURCE_FOLDERS': {'Test': [temp_image_dir]},
            'CATEGORY_NONRECURSIVE': [],
            'VALID_EXTS': ['.jpg', '.png', '.tif']
        }
        
        index = CategoryIndex('Test', config)
        
        # Test exact name match
        results = index.find_by_name("coca cola")
        assert len(results) == 1
        assert "coca_cola.jpg" in results[0]
    
    def test_category_index_barcode_search(self, temp_image_dir):
        """Test barcode-based indexing."""
        config = {
            'SOURCE_FOLDERS': {'Test': [temp_image_dir]},
            'CATEGORY_NONRECURSIVE': [],
            'VALID_EXTS': ['.jpg', '.png', '.tif']
        }
        
        index = CategoryIndex('Test', config)
        
        # Test barcode match
        results = index.find_by_barcode("123456")
        assert len(results) == 1
        assert "123456.jpg" in results[0]
    
    def test_category_index_nonrecursive(self):
        """Test non-recursive indexing."""
        with tempfile.TemporaryDirectory() as temp_dir:
            # Create subdirectory
            sub_dir = os.path.join(temp_dir, "subdir")
            os.makedirs(sub_dir)
            
            # Create files
            Path(os.path.join(temp_dir, "root.jpg")).touch()
            Path(os.path.join(sub_dir, "sub.jpg")).touch()
            
            # Non-recursive config
            config = {
                'SOURCE_FOLDERS': {'Test': [temp_dir]},
                'CATEGORY_NONRECURSIVE': ['Test'],
                'VALID_EXTS': ['.jpg']
            }
            
            index = CategoryIndex('Test', config)
            
            # Should only index root files
            assert len(index.name_index) == 1
            assert any("root.jpg" in path for paths in index.name_index.values() for path in paths)


class TestMatching:
    """Test product matching logic."""
    
    @pytest.fixture
    def setup_matcher(self, temp_image_dir):
        """Setup matcher with test data."""
        config = {
            'SOURCE_FOLDERS': {'Test': [temp_image_dir]},
            'CATEGORY_NONRECURSIVE': [],
            'VALID_EXTS': ['.jpg', '.png', '.tif'],
            'EXT_PRIORITY': ['.tif', '.png', '.jpg'],
            'BARCODE_FIRST_CATEGORIES': ['Test'],
            'LEADING_ZERO_VARIANTS': True
        }
        
        # Mock IndexManager
        class MockIndexManager:
            def __init__(self, config):
                self.config = config
                self.indexes = {}
            
            def get_index(self, category):
                if category not in self.indexes:
                    self.indexes[category] = CategoryIndex(category, self.config)
                return self.indexes[category]
            
            def get_ext_priority(self):
                return self.config.get('EXT_PRIORITY', [])
            
            def is_barcode_first_category(self, category):
                return category in self.config.get('BARCODE_FIRST_CATEGORIES', [])
            
            def get_leading_zero_variants_enabled(self):
                return self.config.get('LEADING_ZERO_VARIANTS', True)
        
        index_manager = MockIndexManager(config)
        matcher = ProductMatcher(index_manager)
        
        return matcher
    
    @pytest.fixture
    def temp_image_dir(self):
        """Create temp directory with test images."""
        temp_dir = tempfile.mkdtemp()
        
        test_files = ["123456.jpg", "coca_cola.jpg"]
        for filename in test_files:
            Path(os.path.join(temp_dir, filename)).touch()
        
        yield temp_dir
        shutil.rmtree(temp_dir)
    
    def test_exact_barcode_match(self, setup_matcher):
        """Test exact barcode matching."""
        result = setup_matcher.match_product(
            product_name="Test Product",
            barcode="123456",
            category="Test",
            barcode_first=True
        )
        
        assert result['match_type'] == 'exact_barcode'
        assert result['exact_match'] is not None
        assert "123456.jpg" in result['exact_match']
    
    def test_exact_name_match(self, setup_matcher):
        """Test exact name matching."""
        result = setup_matcher.match_product(
            product_name="Coca Cola",
            barcode="",
            category="Test",
            barcode_first=False
        )
        
        assert result['match_type'] == 'exact_name'
        assert result['exact_match'] is not None
        assert "coca_cola.jpg" in result['exact_match']
    
    def test_no_match(self, setup_matcher):
        """Test no match scenario."""
        result = setup_matcher.match_product(
            product_name="Nonexistent Product",
            barcode="999999",
            category="Test",
            barcode_first=True
        )
        
        assert result['match_type'] in ['none', 'candidates']
        assert result['exact_match'] is None


class TestManifest:
    """Test manifest operations."""
    
    @pytest.fixture
    def temp_output_dir(self):
        """Create temporary output directory."""
        temp_dir = tempfile.mkdtemp()
        yield temp_dir
        shutil.rmtree(temp_dir)
    
    def test_manifest_create_entry(self, temp_output_dir):
        """Test manifest entry creation."""
        manifest = PageManifest(temp_output_dir, 1)
        
        manifest.add_entry(
            product_name="Test Product",
            barcode="123456",
            page_index=0,
            source_path="/source/test.jpg",
            dest_path="/output/PAGE-1/123456.jpg",
            cutting_price="10.00",
            offer_price="8.00"
        )
        
        # Check entry exists
        assert manifest.entry_exists("Test Product", "123456", 0)
    
    def test_manifest_reuse_existing(self, temp_output_dir):
        """Test reusing existing file from manifest."""
        manifest = PageManifest(temp_output_dir, 1)
        
        # Create fake destination file
        page_dir = Path(temp_output_dir) / "PAGE-1"
        page_dir.mkdir(exist_ok=True)
        dest_file = page_dir / "123456.jpg"
        dest_file.touch()
        
        manifest.add_entry(
            product_name="Test Product",
            barcode="123456",
            page_index=0,
            source_path="/source/test.jpg",
            dest_path=str(dest_file),
            cutting_price="10.00",
            offer_price="8.00"
        )
        
        # Get existing file
        existing = manifest.get_existing_file("Test Product", "123456", 0)
        assert existing == str(dest_file)


class TestCopyingIdempotency:
    """Test idempotent copying behavior."""
    
    @pytest.fixture
    def setup_copier(self):
        """Setup file copier with temp directories."""
        temp_output = tempfile.mkdtemp()
        temp_source = tempfile.mkdtemp()
        
        # Create source image
        source_file = os.path.join(temp_source, "test.jpg")
        Path(source_file).write_text("fake image data")
        
        manifest_manager = ManifestManager(temp_output)
        copier = FileCopier(manifest_manager)
        
        yield copier, temp_output, source_file
        
        shutil.rmtree(temp_output)
        shutil.rmtree(temp_source)
    
    def test_copy_creates_file(self, setup_copier):
        """Test that copy creates file on first run."""
        copier, temp_output, source_file = setup_copier
        
        result = copier.copy_product_image(
            page_number=1,
            page_index=0,
            product_name="Test Product",
            barcode="123456",
            source_path=source_file,
            cutting_price="10.00",
            offer_price="8.00"
        )
        
        assert result['success']
        assert os.path.exists(result['dest_path'])
        assert not result['reused']
    
    def test_recheck_idempotency(self, setup_copier):
        """Test that recheck is idempotent (no duplicates)."""
        copier, temp_output, source_file = setup_copier
        
        products = [{
            'product_name': 'Test Product',
            'barcode': '123456',
            'matched_file': source_file,
            'cutting_price': '10.00',
            'offer_price': '8.00'
        }]
        
        # First recheck
        stats1 = copier.recheck_and_repair(1, products)
        
        # Get files in page directory
        page_dir = Path(temp_output) / "PAGE-1"
        files_before = set(os.listdir(page_dir))
        
        # Second recheck - should not create duplicates
        stats2 = copier.recheck_and_repair(1, products)
        files_after = set(os.listdir(page_dir))
        
        # Files should be identical
        assert files_before == files_after
        assert stats2['already_ok'] > 0
        assert stats2['repaired'] == 0


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
