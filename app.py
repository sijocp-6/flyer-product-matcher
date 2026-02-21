"""
Flask application for Flyer Product Matching System.
Provides routes for upload, mapping, matching, results, and recheck.
"""
import os
import json
import logging
import pickle
from pathlib import Path
from flask import Flask, request, render_template, session, redirect, url_for, jsonify, send_file
from werkzeug.utils import secure_filename
from openpyxl import Workbook
from io import BytesIO
import requests
from PIL import Image
from rembg import remove
from flask_cors import CORS

from excel_handler import ExcelHandler
from indexing import IndexManager
from matching import ProductMatcher
from manifest import ManifestManager
from copying import FileCopier
from indesign_output import InDesignOutputGenerator

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = 'flyer-app-secret-key-change-in-production'
CORS(app)  # Enable CORS for all routes

# Configuration
UPLOAD_FOLDER = Path('uploads')
OUTPUT_FOLDER = Path('OUTPUT')
SESSION_DATA_FOLDER = Path('session_data')
ALLOWED_EXTENSIONS = {'.xlsx', '.xls', '.xlsb'}

UPLOAD_FOLDER.mkdir(exist_ok=True)
OUTPUT_FOLDER.mkdir(exist_ok=True)
SESSION_DATA_FOLDER.mkdir(exist_ok=True)

# Session helpers for large data
def save_session_data(key, data):
    """Save large session data to file."""
    session_id = session.get('session_id')
    if not session_id:
        import uuid
        session_id = str(uuid.uuid4())
        session['session_id'] = session_id
    
    session_file = SESSION_DATA_FOLDER / f"{session_id}_{key}.pkl"
    with open(session_file, 'wb') as f:
        pickle.dump(data, f)
    logger.debug(f"Saved session data: {key}")

def load_session_data(key, default=None):
    """Load large session data from file."""
    session_id = session.get('session_id')
    if not session_id:
        return default
    
    session_file = SESSION_DATA_FOLDER / f"{session_id}_{key}.pkl"
    if session_file.exists():
        with open(session_file, 'rb') as f:
            return pickle.load(f)
    return default

# Global instances (cached per run)
index_manager = IndexManager()
manifest_manager = ManifestManager(OUTPUT_FOLDER)
file_copier = FileCopier(manifest_manager)
product_matcher = ProductMatcher(index_manager)
indesign_generator = InDesignOutputGenerator(OUTPUT_FOLDER)


def allowed_file(filename):
    """Check if file extension is allowed."""
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


@app.route('/')
def index():
    """Upload page."""
    return render_template('upload.html')


@app.route('/upload', methods=['POST'])
def upload_file():
    """Handle Excel file upload."""
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400
    
    file = request.files['file']
    
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    
    if not allowed_file(file.filename):
        return jsonify({'error': 'Invalid file type. Only .xlsx, .xls, .xlsb allowed'}), 400
    
    try:
        # Save uploaded file
        filename = secure_filename(file.filename)
        filepath = UPLOAD_FOLDER / filename
        file.save(filepath)
        
        # Load and validate Excel
        excel_handler = ExcelHandler(filepath)
        if not excel_handler.load():
            return jsonify({'error': 'Failed to load Excel file'}), 400
        
        validation = excel_handler.validate_columns()
        if not validation['valid']:
            return jsonify({
                'error': f"Missing required columns: {', '.join(validation['missing'])}"
            }), 400
        
        # Read products
        products = excel_handler.read_products()
        if not products:
            return jsonify({'error': 'No products found in Excel'}), 400
        
        excel_handler.close()
        
        # Get unique pages
        unique_pages = sorted(set(p['page'] for p in products))
        
        # Get page previews
        page_previews = {}
        for page_num in unique_pages:
            page_products = [p for p in products if p['page'] == page_num]
            page_previews[page_num] = page_products[:3]  # First 3 products
        
        # Store in session (use file-based storage for large data)
        save_session_data('excel_file', str(filepath))
        save_session_data('products', products)
        save_session_data('unique_pages', unique_pages)
        save_session_data('page_previews', page_previews)
        
        logger.info(f"Uploaded file: {filename}, {len(products)} products, {len(unique_pages)} pages")
        
        return redirect(url_for('mapping'))
        
    except Exception as e:
        logger.error(f"Upload error: {e}")
        return jsonify({'error': f'Upload failed: {str(e)}'}), 500


@app.route('/mapping')
def mapping():
    """Page mapping interface."""
    products = load_session_data('products')
    if not products:
        return redirect(url_for('index'))
    
    unique_pages = load_session_data('unique_pages', [])
    page_previews = load_session_data('page_previews', {})
    categories = index_manager.get_categories()
    
    # Output path must always be provided manually by the user
    default_output = ''
    
    return render_template('mapping.html',
                         pages=unique_pages,
                         page_previews=page_previews,
                         categories=categories,
                         default_output=default_output)


@app.route('/process_mapping', methods=['POST'])
def process_mapping():
    """Process page-to-category mapping and perform matching."""
    products = load_session_data('products')
    if not products:
        return jsonify({'error': 'No session data'}), 400
    
    try:
        # Get mapping from request
        mapping_data = request.json
        page_category_map = mapping_data.get('mapping', {})
        custom_output_path = mapping_data.get('output_path', '').strip()
        
        # Validate and set output directory (must be provided by user)
        if not custom_output_path:
            return jsonify({'error': 'Output folder path is required'}), 400
        output_dir = Path(custom_output_path)
        
        # Create output directory if it doesn't exist
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
            logger.info(f"Using output directory: {output_dir.absolute()}")
        except Exception as e:
            logger.error(f"Failed to create output directory: {e}")
            return jsonify({'error': f'Invalid output path: {str(e)}'}), 400
        
        # Update manifest manager and file copier to use custom output path
        custom_manifest_manager = ManifestManager(str(output_dir))
        custom_file_copier = FileCopier(custom_manifest_manager)
        custom_indesign_generator = InDesignOutputGenerator(str(output_dir))
        
        # Convert keys to int and ensure categories are lists
        page_category_map = {}
        for k, v in mapping_data.get('mapping', {}).items():
            page_num = int(k)
            # Ensure v is a list (support both old single category and new multi-category)
            if isinstance(v, list):
                page_category_map[page_num] = v
            else:
                page_category_map[page_num] = [v]
        
        # Process each page
        results = {}
        missing_items = {}
        
        for page_num, categories in page_category_map.items():
            page_products = [p for p in products if p['page'] == page_num]
            
            page_results = []
            page_missing = []
            
            for idx, product in enumerate(page_products):
                # Use multi-category matching if multiple categories selected
                if len(categories) > 1:
                    match_result = product_matcher.match_product_multi_category(
                        product_name=product['product_name'],
                        barcode=product['barcode'],
                        categories=categories,
                        barcode_first=True
                    )
                else:
                    # Single category - use standard matching
                    match_result = product_matcher.match_product(
                        product_name=product['product_name'],
                        barcode=product['barcode'],
                        category=categories[0],
                        barcode_first=True
                    )
                    # Add matched_category for consistency
                    match_result['matched_category'] = categories[0] if match_result.get('exact_match') else None
                
                product_result = {
                    **product,
                    'index': idx,
                    'categories': categories,  # Store all selected categories
                    'matched_category': match_result.get('matched_category'),  # Which one actually matched
                    'match_type': match_result['match_type'],
                    'matched_file': match_result['exact_match'],
                    'candidates': match_result.get('candidates', [])
                }
                
                page_results.append(product_result)
                
                # Track missing items
                if not match_result['exact_match']:
                    # Find candidates for manual review across all categories
                    if len(categories) > 1:
                        candidates = product_matcher.find_candidates_for_manual_review_multi_category(
                            product['product_name'],
                            product['barcode'],
                            categories
                        )
                    else:
                        candidates = product_matcher.find_candidates_for_manual_review(
                            product['product_name'],
                            product['barcode'],
                            categories[0]
                        )
                    product_result['candidates'] = candidates
                    page_missing.append(product_result)
            
            results[page_num] = page_results
            if page_missing:
                missing_items[page_num] = page_missing
        
        # Copy matched files
        for page_num, page_products in results.items():
            for product in page_products:
                if product['matched_file']:
                    copy_result = custom_file_copier.copy_product_image(
                        page_number=page_num,
                        page_index=product['index'],
                        product_name=product['product_name'],
                        barcode=product['barcode'],
                        source_path=product['matched_file'],
                        cutting_price=product['cutting_price'],
                        offer_price=product['offer_price']
                    )
                    
                    if copy_result['success']:
                        product['copied_file'] = copy_result['dest_path']
                        product['reused'] = copy_result.get('reused', False)
        
        # Generate InDesign files
        page_products_map = {page: [p for p in products if p['page'] == page] 
                           for page in page_category_map.keys()}
        indesign_files = custom_indesign_generator.generate_all_indesign_files(
            page_products_map, custom_manifest_manager
        )
        
        # Store results in session (file-based)
        save_session_data('results', results)
        save_session_data('missing_items', missing_items)
        save_session_data('page_category_map', page_category_map)
        save_session_data('indesign_files', indesign_files)
        save_session_data('output_path', str(output_dir.absolute()))  # Store custom output path
        
        return jsonify({
            'success': True,
            'redirect': url_for('results')
        })
        
    except Exception as e:
        logger.error(f"Mapping processing error: {e}", exc_info=True)
        return jsonify({'error': f'Processing failed: {str(e)}'}), 500


@app.route('/results')
def results():
    """Results page showing matched and missing items."""
    results_data = load_session_data('results')
    if not results_data:
        return redirect(url_for('index'))
    
    missing_items = load_session_data('missing_items', {})
    indesign_files = load_session_data('indesign_files', {})
    output_path = load_session_data('output_path', str(OUTPUT_FOLDER.absolute()))
    page_category_map = load_session_data('page_category_map', {})
    categories = index_manager.get_categories()
    
    # Calculate statistics
    total_products = sum(len(products) for products in results_data.values())
    matched_count = sum(
        len([p for p in products if p['matched_file']])
        for products in results_data.values()
    )
    missing_count = sum(len(items) for items in missing_items.values())
    
    stats = {
        'total': total_products,
        'matched': matched_count,
        'missing': missing_count
    }
    
    return render_template('results.html',
                         results=results_data,
                         missing_items=missing_items,
                         indesign_files=indesign_files,
                         stats=stats,
                         output_path=output_path,
                         page_category_map=page_category_map,
                         categories=categories)


@app.route('/recheck_page/<int:page_number>', methods=['POST'])
def recheck_page(page_number):
    """Recheck a specific page: search again for missing products and copy any newly found images.
    This uses the same category mapping and output path as the original run and is idempotent.
    """
    try:
        # Load session data
        results_data = load_session_data('results', {})
        missing_items = load_session_data('missing_items', {})
        output_path = load_session_data('output_path', str(OUTPUT_FOLDER.absolute()))

        if page_number not in results_data:
            return jsonify({'error': 'Page not found'}), 404

        page_products = results_data[page_number]
        page_missing = missing_items.get(page_number, [])

        # Set up fresh index/matcher so new files in category folders are seen
        local_index_manager = IndexManager()
        local_matcher = ProductMatcher(local_index_manager)

        # Use the same output directory as the original run
        recheck_manifest_manager = ManifestManager(output_path)
        recheck_file_copier = FileCopier(recheck_manifest_manager)
        recheck_indesign_generator = InDesignOutputGenerator(output_path)

        stats = {
            'checked': 0,
            'newly_matched': 0,
            'still_missing': 0,
            'copied': 0,
            'reused': 0
        }

        # Re-run matching only for items that are currently missing on this page
        for item in page_missing:
            idx = item.get('index')
            if idx is None or idx >= len(page_products):
                continue

            product = page_products[idx]
            categories = product.get('categories', [])
            # Backward compatibility - check for old 'category' field
            if not categories:
                old_category = product.get('category')
                if old_category:
                    categories = [old_category]
            
            if not categories:
                continue

            stats['checked'] += 1

            # Try to match again across all categories
            if len(categories) > 1:
                match_result = local_matcher.match_product_multi_category(
                    product_name=product['product_name'],
                    barcode=product['barcode'],
                    categories=categories,
                    barcode_first=True
                )
            else:
                match_result = local_matcher.match_product(
                    product_name=product['product_name'],
                    barcode=product['barcode'],
                    category=categories[0],
                    barcode_first=True
                )
                match_result['matched_category'] = categories[0] if match_result.get('exact_match') else None

            if match_result['exact_match']:
                # Update product with new match
                product['matched_file'] = match_result['exact_match']
                product['match_type'] = match_result['match_type']
                product['matched_category'] = match_result.get('matched_category')
                product['candidates'] = match_result.get('candidates', [])
                stats['newly_matched'] += 1

                # Copy the image into the page output folder (idempotent via manifest)
                copy_result = recheck_file_copier.copy_product_image(
                    page_number=page_number,
                    page_index=idx,
                    product_name=product['product_name'],
                    barcode=product['barcode'],
                    source_path=product['matched_file'],
                    cutting_price=product['cutting_price'],
                    offer_price=product['offer_price']
                )

                if copy_result['success']:
                    product['copied_file'] = copy_result['dest_path']
                    product['reused'] = copy_result.get('reused', False)
                    if copy_result.get('reused'):
                        stats['reused'] += 1
                    else:
                        stats['copied'] += 1
            else:
                stats['still_missing'] += 1

        # Rebuild missing items list for this page based on updated results
        new_page_missing = [p for p in page_products if not p.get('matched_file')]
        if new_page_missing:
            missing_items[page_number] = new_page_missing
        elif page_number in missing_items:
            del missing_items[page_number]

        # Save updated results and missing items back to session
        save_session_data('results', results_data)
        save_session_data('missing_items', missing_items)

        # Regenerate InDesign file for this page using the current manifest
        products_list = load_session_data('products', [])
        page_products_original = [p for p in products_list if p['page'] == page_number]
        manifest = recheck_manifest_manager.get_manifest(page_number)
        indesign_file = recheck_indesign_generator.generate_indesign_file(
            page_number, page_products_original, manifest
        )

        return jsonify({
            'success': True,
            'stats': stats,
            'indesign_file': indesign_file
        })

    except Exception as e:
        logger.error(f"Recheck error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/recheck_all_pages', methods=['POST'])
def recheck_all_pages():
    """Recheck all pages with missing items at once."""
    try:
        results_data = load_session_data('results', {})
        missing_items = load_session_data('missing_items', {})
        output_path = load_session_data('output_path', str(OUTPUT_FOLDER.absolute()))
        
        if not missing_items:
            return jsonify({'success': True, 'message': 'No missing items to recheck'})
        
        # Set up fresh index/matcher
        local_index_manager = IndexManager()
        local_matcher = ProductMatcher(local_index_manager)
        recheck_manifest_manager = ManifestManager(output_path)
        recheck_file_copier = FileCopier(recheck_manifest_manager)
        recheck_indesign_generator = InDesignOutputGenerator(output_path)
        
        total_stats = {
            'pages_checked': 0,
            'total_checked': 0,
            'newly_matched': 0,
            'still_missing': 0
        }
        
        # Recheck each page that has missing items
        for page_number in list(missing_items.keys()):
            page_products = results_data.get(page_number, [])
            page_missing = missing_items[page_number]
            
            total_stats['pages_checked'] += 1
            
            for item in page_missing:
                idx = item.get('index')
                if idx is None or idx >= len(page_products):
                    continue
                
                product = page_products[idx]
                categories = product.get('categories', [])
                # Backward compatibility - check for old 'category' field
                if not categories:
                    old_category = product.get('category')
                    if old_category:
                        categories = [old_category]
                
                if not categories:
                    continue
                
                total_stats['total_checked'] += 1
                
                # Try to match again across all categories
                if len(categories) > 1:
                    match_result = local_matcher.match_product_multi_category(
                        product_name=product['product_name'],
                        barcode=product['barcode'],
                        categories=categories,
                        barcode_first=True
                    )
                else:
                    match_result = local_matcher.match_product(
                        product_name=product['product_name'],
                        barcode=product['barcode'],
                        category=categories[0],
                        barcode_first=True
                    )
                    match_result['matched_category'] = categories[0] if match_result.get('exact_match') else None
                
                if match_result['exact_match']:
                    product['matched_file'] = match_result['exact_match']
                    product['match_type'] = match_result['match_type']
                    product['matched_category'] = match_result.get('matched_category')
                    product['candidates'] = match_result.get('candidates', [])
                    total_stats['newly_matched'] += 1
                    
                    # Copy the image
                    copy_result = recheck_file_copier.copy_product_image(
                        page_number=page_number,
                        page_index=idx,
                        product_name=product['product_name'],
                        barcode=product['barcode'],
                        source_path=product['matched_file'],
                        cutting_price=product['cutting_price'],
                        offer_price=product['offer_price']
                    )
                    
                    if copy_result['success']:
                        product['copied_file'] = copy_result['dest_path']
                        product['reused'] = copy_result.get('reused', False)
                else:
                    total_stats['still_missing'] += 1
            
            # Rebuild missing items list for this page
            new_page_missing = [p for p in page_products if not p.get('matched_file')]
            if new_page_missing:
                missing_items[page_number] = new_page_missing
            elif page_number in missing_items:
                del missing_items[page_number]
            
            # Regenerate InDesign file
            products_list = load_session_data('products', [])
            page_products_original = [p for p in products_list if p['page'] == page_number]
            manifest = recheck_manifest_manager.get_manifest(page_number)
            recheck_indesign_generator.generate_indesign_file(
                page_number, page_products_original, manifest
            )
        
        # Save updated data
        save_session_data('results', results_data)
        save_session_data('missing_items', missing_items)
        
        return jsonify({
            'success': True,
            'stats': total_stats
        })
        
    except Exception as e:
        logger.error(f"Recheck all error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/change_page_category', methods=['POST'])
def change_page_category():
    """Change the category for a page and rematch all products."""
    try:
        data = request.json
        page_number = int(data['page'])
        new_category = data['category']
        
        results_data = load_session_data('results', {})
        missing_items = load_session_data('missing_items', {})
        page_category_map = load_session_data('page_category_map', {})
        output_path = load_session_data('output_path', str(OUTPUT_FOLDER.absolute()))
        products_list = load_session_data('products', [])
        
        if page_number not in results_data:
            return jsonify({'error': 'Page not found'}), 404
        
        # Update category map
        page_category_map[page_number] = new_category
        
        # Get all products for this page
        page_products_original = [p for p in products_list if p['page'] == page_number]
        
        # Set up matcher with fresh index
        local_index_manager = IndexManager()
        local_matcher = ProductMatcher(local_index_manager)
        rematch_manifest_manager = ManifestManager(output_path)
        rematch_file_copier = FileCopier(rematch_manifest_manager)
        rematch_indesign_generator = InDesignOutputGenerator(output_path)
        
        # Rematch all products on this page with new category
        page_results = []
        page_missing = []
        
        for idx, product in enumerate(page_products_original):
            match_result = local_matcher.match_product(
                product_name=product['product_name'],
                barcode=product['barcode'],
                category=new_category,
                barcode_first=True
            )
            
            product_result = {
                **product,
                'index': idx,
                'category': new_category,
                'match_type': match_result['match_type'],
                'matched_file': match_result['exact_match'],
                'candidates': match_result.get('candidates', [])
            }
            
            page_results.append(product_result)
            
            if not match_result['exact_match']:
                candidates = local_matcher.find_candidates_for_manual_review(
                    product['product_name'],
                    product['barcode'],
                    new_category
                )
                product_result['candidates'] = candidates
                page_missing.append(product_result)
            else:
                # Copy matched file
                copy_result = rematch_file_copier.copy_product_image(
                    page_number=page_number,
                    page_index=idx,
                    product_name=product['product_name'],
                    barcode=product['barcode'],
                    source_path=product_result['matched_file'],
                    cutting_price=product['cutting_price'],
                    offer_price=product['offer_price']
                )
                
                if copy_result['success']:
                    product_result['copied_file'] = copy_result['dest_path']
                    product_result['reused'] = copy_result.get('reused', False)
        
        # Update results
        results_data[page_number] = page_results
        
        if page_missing:
            missing_items[page_number] = page_missing
        elif page_number in missing_items:
            del missing_items[page_number]
        
        # Regenerate InDesign file
        manifest = rematch_manifest_manager.get_manifest(page_number)
        rematch_indesign_generator.generate_indesign_file(
            page_number, page_products_original, manifest
        )
        
        # Save updated data
        save_session_data('results', results_data)
        save_session_data('missing_items', missing_items)
        save_session_data('page_category_map', page_category_map)
        
        return jsonify({
            'success': True,
            'message': f'Page {page_number} category changed to {new_category}'
        })
        
    except Exception as e:
        logger.error(f"Change category error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/accept_candidate', methods=['POST'])
def accept_candidate():
    """Accept a candidate image for a missing product."""
    try:
        data = request.json
        page_num = int(data['page'])
        product_idx = int(data['product_index'])
        candidate_path = data['candidate_path']
        
        results_data = load_session_data('results', {})
        
        if page_num not in results_data:
            return jsonify({'error': 'Page not found'}), 404
        
        page_products = results_data[page_num]
        
        if product_idx >= len(page_products):
            return jsonify({'error': 'Product not found'}), 404
        
        product = page_products[product_idx]
        
        # Copy the accepted candidate
        copy_result = file_copier.copy_product_image(
            page_number=page_num,
            page_index=product_idx,
            product_name=product['product_name'],
            barcode=product['barcode'],
            source_path=candidate_path,
            cutting_price=product['cutting_price'],
            offer_price=product['offer_price']
        )
        
        if copy_result['success']:
            # Update session data
            product['matched_file'] = candidate_path
            product['copied_file'] = copy_result['dest_path']
            product['match_type'] = 'manual'
            
            # Update results in session (file-based)
            save_session_data('results', results_data)
            
            # Regenerate InDesign file
            products_list = load_session_data('products', [])
            page_products_original = [p for p in products_list if p['page'] == page_num]
            manifest = manifest_manager.get_manifest(page_num)
            indesign_file = indesign_generator.generate_indesign_file(
                page_num, page_products_original, manifest
            )
            
            return jsonify({
                'success': True,
                'copied_file': copy_result['dest_path']
            })
        else:
            return jsonify({'error': copy_result.get('error')}), 500
            
    except Exception as e:
        logger.error(f"Accept candidate error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/upload_manual', methods=['POST'])
def upload_manual():
    """Handle manual image upload for missing product."""
    try:
        if 'image' not in request.files:
            return jsonify({'error': 'No image provided'}), 400
        
        page_num = int(request.form['page'])
        product_idx = int(request.form['product_index'])
        
        image_file = request.files['image']
        
        # Save uploaded image temporarily
        temp_filename = secure_filename(image_file.filename)
        temp_path = UPLOAD_FOLDER / temp_filename
        image_file.save(temp_path)
        
        results_data = load_session_data('results', {})
        product = results_data[page_num][product_idx]
        
        # Copy to page directory
        copy_result = file_copier.copy_product_image(
            page_number=page_num,
            page_index=product_idx,
            product_name=product['product_name'],
            barcode=product['barcode'],
            source_path=str(temp_path),
            cutting_price=product['cutting_price'],
            offer_price=product['offer_price']
        )
        
        # Clean up temp file
        os.remove(temp_path)
        
        if copy_result['success']:
            # Update session
            product['matched_file'] = str(temp_path)
            product['copied_file'] = copy_result['dest_path']
            product['match_type'] = 'manual_upload'
            save_session_data('results', results_data)
            
            # Regenerate InDesign file
            products_list = load_session_data('products', [])
            page_products_original = [p for p in products_list if p['page'] == page_num]
            manifest = manifest_manager.get_manifest(page_num)
            indesign_file = indesign_generator.generate_indesign_file(
                page_num, page_products_original, manifest
            )
            
            return jsonify({
                'success': True,
                'copied_file': copy_result['dest_path']
            })
        else:
            return jsonify({'error': copy_result.get('error')}), 500
            
    except Exception as e:
        logger.error(f"Manual upload error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/debug_page/<int:page_number>')
def debug_page(page_number):
    """Debug endpoint showing detailed page information."""
    try:
        results_data = load_session_data('results', {})
        
        if page_number not in results_data:
            return jsonify({'error': 'Page not found'}), 404
        
        manifest = manifest_manager.get_manifest(page_number)
        
        debug_info = {
            'page_number': page_number,
            'products': results_data[page_number],
            'manifest': manifest.get_all_entries(),
            'page_dir': str(manifest.page_dir),
            'manifest_path': str(manifest.manifest_path)
        }
        
        return jsonify(debug_info)
        
    except Exception as e:
        logger.error(f"Debug error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/download_missing_page/<int:page_number>')
def download_missing_page(page_number):
    """Download missing items for a specific page as Excel file."""
    try:
        missing_items = load_session_data('missing_items', {})
        
        if page_number not in missing_items or not missing_items[page_number]:
            return jsonify({'error': 'No missing items for this page'}), 404
        
        # Create Excel workbook
        wb = Workbook()
        ws = wb.active
        ws.title = f"Page {page_number} Missing"
        
        # Add headers
        headers = ['PAGE', 'PRODUCT NAME', 'BARCODE', 'CATEGORY', 'CUTTING PRICE', 'OFFER PRICE']
        ws.append(headers)
        
        # Style headers
        for cell in ws[1]:
            cell.font = cell.font.copy(bold=True)
        
        # Add missing items
        for item in missing_items[page_number]:
            ws.append([
                page_number,
                item.get('product_name', ''),
                item.get('barcode', ''),
                item.get('category', ''),
                item.get('cutting_price', ''),
                item.get('offer_price', '')
            ])
        
        # Auto-adjust column widths
        for column in ws.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            ws.column_dimensions[column_letter].width = adjusted_width
        
        # Save to BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        filename = f"Missing_Items_Page_{page_number}.xlsx"
        
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        logger.error(f"Download missing page error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/download_all_missing')
def download_all_missing():
    """Download all missing items from all pages as a single Excel file."""
    try:
        missing_items = load_session_data('missing_items', {})
        
        if not missing_items:
            return jsonify({'error': 'No missing items found'}), 404
        
        # Create Excel workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "All Missing Items"
        
        # Add headers
        headers = ['PAGE', 'PRODUCT NAME', 'BARCODE', 'CATEGORY', 'CUTTING PRICE', 'OFFER PRICE']
        ws.append(headers)
        
        # Style headers
        for cell in ws[1]:
            cell.font = cell.font.copy(bold=True)
        
        # Add missing items from all pages (sorted by page number)
        for page_number in sorted(missing_items.keys()):
            for item in missing_items[page_number]:
                ws.append([
                    page_number,
                    item.get('product_name', ''),
                    item.get('barcode', ''),
                    item.get('category', ''),
                    item.get('cutting_price', ''),
                    item.get('offer_price', '')
                ])
        
        # Auto-adjust column widths
        for column in ws.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            ws.column_dimensions[column_letter].width = adjusted_width
        
        # Save to BytesIO
        output = BytesIO()
        wb.save(output)
        output.seek(0)
        
        filename = "All_Missing_Items.xlsx"
        
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        logger.error(f"Download all missing error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/search_google_images')
def search_google_images():
    """Search for product images using Google Custom Search API."""
    try:
        product_name = request.args.get('product_name', '')
        logger.info(f"Search google images called with product_name: {product_name}")
        
        if not product_name:
            return jsonify({'error': 'Product name required'}), 400
        
        # Google Custom Search API configuration
        api_key = os.environ.get('GOOGLE_API_KEY', '')
        cx = os.environ.get('GOOGLE_CX', '')  # Custom Search Engine ID
        
        logger.info(f"API Key exists: {bool(api_key)}, CX exists: {bool(cx)}")
        
        if not api_key or not cx:
            # Generate local placeholder images if API not configured
            logger.warning("Google API not configured, generating local placeholder images")
            try:
                result = generate_placeholder_images(product_name)
                logger.info("Placeholder images generated successfully")
                return result
            except Exception as gen_error:
                logger.error(f"Failed to generate placeholder images: {gen_error}", exc_info=True)
                return jsonify({'error': f'Image generation failed: {str(gen_error)}'}), 500
        
        # Call Google Custom Search API
        url = "https://www.googleapis.com/customsearch/v1"
        params = {
            'key': api_key,
            'cx': cx,
            'q': product_name,
            'searchType': 'image',
            'num': 10,
            'imgSize': 'MEDIUM',
            'safe': 'active'
        }
        
        logger.info(f"Calling Google API with query: {product_name}")
        response = requests.get(url, params=params, timeout=10)
        data = response.json()
        
        # Check for API errors
        if 'error' in data:
            error_msg = data['error'].get('message', 'Unknown API error')
            logger.error(f"Google API error: {error_msg}")
            # Check if it's a billing/access error
            if 'does not have the access' in error_msg.lower() or 'billing' in error_msg.lower():
                logger.warning("Google API requires billing to be enabled")
            # Fallback to placeholder images on API error
            result = generate_placeholder_images(product_name)
            # Add a note about the error
            result_json = result.get_json()
            result_json['api_error'] = 'Google API requires billing. Using placeholder images.'
            return jsonify(result_json)
        
        images = []
        if 'items' in data:
            for item in data['items']:
                images.append({
                    'url': item.get('link', ''),
                    'thumbnail': item.get('image', {}).get('thumbnailLink', ''),
                    'title': item.get('title', ''),
                    'width': item.get('image', {}).get('width', 0),
                    'height': item.get('image', {}).get('height', 0)
                })
        
        logger.info(f"Google API returned {len(images)} images")
        
        # If no images found, fallback to placeholder
        if not images:
            logger.warning("No images from Google API, using placeholders")
            return generate_placeholder_images(product_name)
        
        return jsonify({'images': images})
        
    except Exception as e:
        logger.error(f"Google image search error: {e}", exc_info=True)
        # Fallback to local placeholder images on error
        return generate_placeholder_images(product_name)


def generate_placeholder_images(product_name):
    """Generate local placeholder images using PIL."""
    logger.info(f"Starting generate_placeholder_images for: {product_name}")
    try:
        from PIL import Image, ImageDraw, ImageFont
        logger.info("PIL imported successfully")
        
        colors = [
            (255, 107, 107), (78, 205, 196), (69, 183, 209), (150, 206, 180),
            (255, 234, 167), (221, 160, 221), (152, 216, 200), (247, 220, 111),
            (187, 143, 206), (133, 193, 233)
        ]
        
        images = []
        
        # Create output directory for temp images if not exists
        temp_img_dir = UPLOAD_FOLDER / 'temp_images'
        logger.info(f"Creating temp directory: {temp_img_dir}")
        temp_img_dir.mkdir(exist_ok=True)
        logger.info("Temp directory created/verified")
        
        # Clean up old placeholder images (older than 1 hour)
        try:
            import time
            current_time = time.time()
            for old_file in temp_img_dir.glob('placeholder_*.png'):
                if current_time - old_file.stat().st_mtime > 3600:
                    old_file.unlink()
        except Exception as cleanup_error:
            logger.warning(f"Failed to cleanup old images: {cleanup_error}")
        
        logger.info("Starting image generation loop")
        for i in range(10):
            try:
                logger.info(f"Generating image {i+1}/10")
                # Create image with color
                img = Image.new('RGB', (300, 200), colors[i])
                draw = ImageDraw.Draw(img)
                
                # Add text - simplified approach
                display_name = product_name[:20] if len(product_name) > 20 else product_name
                text = f"{display_name}\nImg {i+1}"
                
                # Use default font to avoid compatibility issues
                try:
                    font = ImageFont.load_default()
                    logger.info("Using default font")
                except Exception as font_error:
                    logger.error(f"Failed to load default font: {font_error}")
                    # If even default font fails, create image without text
                    font = None
                
                if font:
                    try:
                        # Simple text drawing without complex calculations
                        # Position text at center approximately
                        draw.text((50, 80), text, font=font, fill=(255, 255, 255))
                        logger.info(f"Text drawn successfully")
                    except Exception as text_error:
                        logger.warning(f"Could not draw text: {text_error}")
                
                # Save to file with unique name
                safe_hash = abs(hash(product_name + str(i))) % 10000000
                img_path = temp_img_dir / f"placeholder_{safe_hash}.png"
                logger.info(f"Saving image to: {img_path}")
                img.save(img_path, 'PNG')
                logger.info(f"Image {i+1} saved successfully")
                
                # Create URL for the image
                img_url = f"/temp_image/{img_path.name}"
                
                images.append({
                    'url': img_url,
                    'thumbnail': img_url,
                    'title': f'{product_name} - Image {i+1}'
                })
            except Exception as img_error:
                logger.error(f"Failed to generate image {i}: {img_error}", exc_info=True)
                continue
        
        if not images:
            return jsonify({'images': [], 'error': 'Failed to generate any images'}), 500
        
        return jsonify({
            'images': images,
            'note': 'Using locally generated placeholder images'
        })
        
    except ImportError as ie:
        logger.error(f"PIL not installed: {ie}")
        return jsonify({'images': [], 'error': 'Image generation library not available'}), 500
    except Exception as e:
        logger.error(f"Failed to generate placeholder images: {e}", exc_info=True)
        return jsonify({'images': [], 'error': f'Failed to generate images: {str(e)}'}), 500


@app.route('/temp_image/<filename>')
def serve_temp_image(filename):
    """Serve temporary generated images."""
    try:
        temp_img_dir = UPLOAD_FOLDER / 'temp_images'
        return send_file(temp_img_dir / filename, mimetype='image/png')
    except Exception as e:
        logger.error(f"Failed to serve temp image: {e}")
        return jsonify({'error': 'Image not found'}), 404


@app.route('/search_duckduckgo_images')
def search_duckduckgo_images():
    """Search for product images using DuckDuckGo (free, no API key needed)."""
    try:
        product_name = request.args.get('product_name', '')
        custom_search = request.args.get('custom_search', '')
        
        # Use custom search if provided, otherwise use product name
        search_query = custom_search if custom_search else product_name
        
        logger.info(f"Search DuckDuckGo images called with query: {search_query}")
        
        if not product_name:
            return jsonify({'error': 'Product name required'}), 400
        
        # Test if duckduckgo_search is available
        try:
            from duckduckgo_search import DDGS
            logger.info("DDGS imported successfully")
        except ImportError as ie:
            logger.error(f"Failed to import DDGS: {ie}")
            return generate_placeholder_images(product_name)
        
        # DuckDuckGo image search using their HTML interface
        # This is a scraper approach since DuckDuckGo doesn't have an official API
        try:
            logger.info(f"Searching DuckDuckGo for: {search_query}")
            ddgs = DDGS()
            results = list(ddgs.images(search_query, max_results=10))
            logger.info(f"DuckDuckGo returned {len(results)} results")
            
            images = []
            for result in results:
                images.append({
                    'url': result.get('image', ''),
                    'thumbnail': result.get('thumbnail', result.get('image', '')),
                    'title': result.get('title', ''),
                    'width': result.get('width', 0),
                    'height': result.get('height', 0)
                })
            
            logger.info(f"DuckDuckGo returned {len(images)} images")
            
            if not images:
                logger.warning("No images from DuckDuckGo, using placeholders")
                return generate_placeholder_images(product_name)
            
            return jsonify({'images': images})
                
        except ImportError as ie:
            logger.warning(f"duckduckgo_search not installed: {ie}")
            return generate_placeholder_images(product_name)
        except Exception as ddgs_error:
            logger.error(f"DuckDuckGo search error: {ddgs_error}", exc_info=True)
            return generate_placeholder_images(product_name)
        
    except Exception as e:
        logger.error(f"DuckDuckGo image search error: {e}", exc_info=True)
        return generate_placeholder_images(product_name)


@app.route('/download_image')
def download_image():
    """Download an image from URL or local file."""
    try:
        image_url = request.args.get('url', '')
        filename = request.args.get('filename', 'image.jpg')
        
        if not image_url:
            return jsonify({'error': 'Image URL required'}), 400
        
        # Check if it's a local temp image
        if image_url.startswith('/temp_image/'):
            temp_img_dir = UPLOAD_FOLDER / 'temp_images'
            img_name = image_url.replace('/temp_image/', '')
            img_path = temp_img_dir / img_name
            
            if img_path.exists():
                return send_file(
                    img_path,
                    mimetype='image/png',
                    as_attachment=True,
                    download_name=secure_filename(filename)
                )
            else:
                return jsonify({'error': 'Image file not found'}), 404
        
        # Download image from external URL
        try:
            response = requests.get(image_url, timeout=30, stream=True)
            response.raise_for_status()
            
            # Get content type
            content_type = response.headers.get('content-type', 'image/jpeg')
            
            # Create BytesIO object
            image_data = BytesIO(response.content)
            image_data.seek(0)
            
            return send_file(
                image_data,
                mimetype=content_type,
                as_attachment=True,
                download_name=secure_filename(filename)
            )
        except requests.exceptions.RequestException as e:
            logger.warning(f"Failed to download external image: {e}")
            return jsonify({'error': f'Failed to download image: {str(e)}'}), 500
        
    except Exception as e:
        logger.error(f"Download image error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


@app.route('/remove_background', methods=['POST'])
def remove_background():
    """Remove background from an image using BiRefNet API."""
    try:
        data = request.json
        image_url = data.get('url', '')
        filename = data.get('filename', 'image_no_bg.png')
        
        if not image_url:
            return jsonify({'error': 'Image URL required'}), 400
        
        input_image = None
        
        # Check if it's a local temp image
        if image_url.startswith('/temp_image/'):
            temp_img_dir = UPLOAD_FOLDER / 'temp_images'
            img_name = image_url.replace('/temp_image/', '')
            img_path = temp_img_dir / img_name
            
            if img_path.exists():
                with open(img_path, 'rb') as f:
                    input_image = f.read()
            else:
                return jsonify({'error': 'Image file not found'}), 404
        else:
            # Download image from external URL
            try:
                response = requests.get(image_url, timeout=30)
                response.raise_for_status()
                input_image = response.content
            except requests.exceptions.RequestException as e:
                logger.warning(f"Failed to download external image for bg removal: {e}")
                return jsonify({'error': f'Failed to download image: {str(e)}'}), 500
        
        # Try BiRefNet API first (free, no API key needed)
        try:
            logger.info("Trying BiRefNet for background removal")
            
            # Use BiRefNet Hugging Face Space API
            import base64
            from PIL import Image
            import io
            
            # Convert image to base64
            img_base64 = base64.b64encode(input_image).decode('utf-8')
            
            # Call BiRefNet API
            birefnet_url = "https://api-inference.huggingface.co/models/ZhengPeng7/BiRefNet"
            headers = {
                "Content-Type": "application/json"
            }
            
            # Try without API key first (may work for demo)
            payload = {
                "inputs": img_base64
            }
            
            response = requests.post(birefnet_url, headers=headers, json=payload, timeout=60)
            
            if response.status_code == 200:
                # BiRefNet returns the processed image directly
                output_image = response.content
                logger.info("BiRefNet background removal successful")
            else:
                # Fallback to rembg if BiRefNet fails
                logger.warning(f"BiRefNet failed with status {response.status_code}, falling back to rembg")
                output_image = remove(input_image)
                
        except Exception as birefnet_error:
            logger.warning(f"BiRefNet error: {birefnet_error}, falling back to rembg")
            # Fallback to rembg
            output_image = remove(input_image)
        
        # Create BytesIO object
        image_data = BytesIO(output_image)
        image_data.seek(0)
        
        return send_file(
            image_data,
            mimetype='image/png',
            as_attachment=True,
            download_name=secure_filename(filename.replace('.jpg', '.png').replace('.jpeg', '.png'))
        )
        
    except Exception as e:
        logger.error(f"Remove background error: {e}", exc_info=True)
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    try:
        app.run(debug=True, host='0.0.0.0', port=5000)
    except Exception as e:
        logger.critical(f"Flask app crashed: {e}", exc_info=True)
        raise
