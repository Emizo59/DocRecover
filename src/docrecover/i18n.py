"""Bilingual English & Arabic localization with RTL BiDi formatting helpers."""

from __future__ import annotations

from typing import Any

# Unicode Left-to-Right Isolate / Pop Directional Isolate
LRI = "\u2066"
PDI = "\u2069"


def ltr_isolate(text: str) -> str:
    """Wrap paths, drive letters, and sizes so they render cleanly inside Arabic RTL strings."""
    return f"{LRI}{text}{PDI}"


TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        # App chrome
        "app_title": "DocRecover — Document Recovery",
        "app_name": "DocRecover",
        "app_subtitle": "Simple Document Recovery",
        "lang_switch_label": "العربية",
        "lang_tooltip": "Switch language to Arabic",
        "theme_light": "Light",
        "theme_dark": "Dark",
        "theme_tooltip_to_dark": "Switch to Dark Theme",
        "theme_tooltip_to_light": "Switch to Light Theme",
        "btn_advanced": "Advanced",
        "btn_advanced_tooltip": "Optional advanced settings (not needed for normal recovery)",
        "admin_badge_active": "Full Drive Access",
        "admin_badge_limited": "Enable Full Drive Scan",
        "admin_badge_limited_tooltip": "Click to allow scanning permanently deleted files on drives",
        # 5-Step navigation
        "step_1": "1. Select Drive",
        "step_2": "2. File Types",
        "step_3": "3. Scan",
        "step_4": "4. Results",
        "step_5": "5. Recover",
        # Home View (Step 1 + Step 2 + Step 3 CTA)
        "home_heading": "Recover Deleted Documents",
        "home_subheading": "Choose a drive, pick your document types, and start scanning. No technical steps needed.",
        "step1_title": "Step 1 — Select Drive",
        "step1_subtitle": "Click the drive where your deleted files were located.",
        "btn_refresh_drives": "Refresh Drives",
        "no_drives_found": "No drives could be detected. Connect a drive and click Refresh.",
        "drive_default_name": "Local Disk",
        "drive_removable_name": "Removable Drive",
        "drive_image_name": "Disk Image",
        "drive_capacity_label": "Total: {total}",
        "drive_available_label": "{free} available",
        "drive_system_badge": "System",
        "drive_selected_badge": "Selected",
        # Drive media types
        "media_nvme_ssd": "NVMe SSD",
        "media_ssd": "SSD",
        "media_hdd": "Hard Drive (HDD)",
        "media_usb_flash": "USB Flash Drive",
        "media_external_drive": "External Drive",
        "media_optical": "Optical Drive",
        "media_network": "Network Drive",
        "media_virtual": "Virtual Drive",
        "media_unknown": "Storage Drive",
        # Step 2 — File Types
        "step2_title": "Step 2 — Choose File Types",
        "step2_subtitle": "Select which document types to search for.",
        "type_word": "Word",
        "type_word_desc": ".docx, .doc",
        "type_excel": "Excel",
        "type_excel_desc": ".xlsx, .xls, .xlsm, .csv",
        "type_pdf": "PDF",
        "type_pdf_desc": ".pdf",
        "type_powerpoint": "PowerPoint",
        "type_powerpoint_desc": ".pptx, .ppt",
        "type_all_docs": "All Supported Documents",
        "type_all_docs_desc": "Word, Excel, PDF & PowerPoint",
        # Step 3 CTA
        "btn_start_scan": "Start Scan",
        "btn_start_search": "Search",
        "filename_search_title": "Search by Filename (Optional)",
        "filename_search_placeholder": "Enter exact or partial filename (e.g. sales and paymend 2026)...",
        "filename_search_hint": "Case-insensitive. Exact spelling is preserved (no auto-correction). Leave empty to scan all documents.",
        "ssd_trim_warning_title": "SSD / NVMe Drive Notice (TRIM Limitation)",
        "ssd_trim_warning_body": (
            "This is a solid-state drive (SSD). On SSDs, Windows TRIM may permanently erase deleted file data shortly after deletion. "
            "Matching filenames may still appear in drive records even if their contents can no longer be recovered."
        ),
        "btn_view_last_results": "View Results ({count})",
        "home_hint_select_drive": "Select a drive above to begin.",
        "home_hint_select_type": "Select at least one document type.",
        "home_hint_ready": "Ready to scan {drive} for {types}.",
        "home_hint_ready_query": "Ready to search {drive} for \"{query}\" ({types}).",
        # Admin elevation friendly prompt
        "admin_prompt_title": "Allow Full Drive Scanning?",
        "admin_prompt_body": (
            "To find permanently deleted files on {drive}, Windows needs Administrator permission.\n\n"
            "• Grant Permission (Recommended): Searches both the Recycle Bin and permanently deleted files on the drive.\n"
            "• Quick Scan Only: Searches only the Recycle Bin without needing Administrator permission."
        ),
        "admin_prompt_grant": "Grant Permission (Recommended)",
        "admin_prompt_quick": "Quick Scan Only",
        "admin_prompt_cancel": "Cancel",
        "admin_elevation_declined": "Administrator permission was not granted. You can still run a Quick Scan or try again anytime.",
        # Scan View (Step 3)
        "scan_title": "Scanning {drive}",
        "scan_subtitle": "Searching for your deleted documents. Your drive is opened read-only and is not modified.",
        "scan_elapsed": "Elapsed Time",
        "scan_found": "Files Found",
        "scan_stage_label": "Current Stage",
        "scan_progress_preparing": "Measuring drive...",
        "scan_progress_percent": "{pct}% complete",
        "btn_cancel_scan": "Cancel Scan",
        "scan_cancelling": "Stopping scan safely...",
        # Scan stages (plain language)
        "stage_preparing": "Preparing read-only drive access...",
        "stage_recycle_bin": "Checking Recycle Bin...",
        "stage_active_search": "Searching accessible folders and AutoRecover locations...",
        "stage_deleted_records": "Scanning filesystem records and folder indexes...",
        "stage_validating": "Verifying file structure, workbook sheets, and readability...",
        "stage_deep_carving": "Deep searching drive for recoverable document content...",
        "stage_finishing": "Organizing discovered candidates...",
        # Scan completion notices
        "scan_cancelled_title": "Scan Stopped",
        "scan_cancelled_with_files": "The scan was stopped early. {count} file(s) were already found and are ready to review.",
        "scan_cancelled_no_files": "The scan was cancelled before any files were found.",
        "scan_limited_banner": (
            "Quick Scan finished (Recycle Bin only). For permanently deleted files, click "
            "'Enable Full Drive Scan' at the top."
        ),
        # Results View (Step 4)
        "results_title": "Scan Results",
        "results_subtitle": "{count} document(s) found on {drive}",
        "results_subtitle_query": "{count} candidate(s) found on {drive} for \"{query}\"",
        "results_empty_title": "No Deleted Documents Found",
        "results_empty_subtitle": (
            "No matching deleted documents were found on {drive}. "
            "You can try running a Deep Scan to search deeper across the drive, or choose another drive."
        ),
        "results_filter_empty": "No files match your current search or filters.",
        "stat_total": "Total Found",
        "stat_fully": "Fully Recovered",
        "stat_partial": "Partially Recovered",
        "stat_invalid": "Invalid",
        "search_placeholder": "Search by filename or folder...",
        "filter_type_all": "All File Types",
        "filter_status_all": "All Statuses",
        "btn_select_all_valid": "Select All Valid Files",
        "btn_clear_selection": "Clear Selection",
        "btn_preview": "Preview",
        "btn_deep_scan": "Run Deep Scan",
        "btn_deep_scan_tooltip": "Search raw drive space for documents whose file records were erased",
        "btn_new_scan": "New Scan",
        "btn_recover_selected": "Recover Selected Files",
        "selection_summary": "{count} file(s) selected ({size})",
        "selection_summary_none": "Select files using the checkboxes to recover them",
        # Table headers
        "col_select": "",
        "col_filename": "Filename",
        "col_ext": "Ext",
        "col_type": "File Type",
        "col_size": "Size",
        "col_method": "Recovery Method",
        "col_status": "Recovery Status",
        "col_integrity": "Integrity",
        "col_confidence": "Confidence",
        "col_location": "Original Path",
        "col_actions": "Preview",
        "location_unknown": "Original folder unknown",
        "filename_unknown_hint": "(Original filename unknown)",
        "preview_unavailable_btn": "Unavailable",
        # 5 Match classifications
        "match_exact_name_and_content": "Exact Match + Content",
        "match_matching_name_no_content": "Name Found (No Content)",
        "match_content_unknown_name": "Content Only (No Name)",
        "match_partial_recovery": "Partial Recovery",
        "match_invalid_or_corrupted": "Invalid / Corrupted",
        # Confidence levels
        "conf_high": "High",
        "conf_medium": "Medium",
        "conf_low": "Low",
        "conf_metadata_only": "Name Only",
        "conf_none": "None",
        # Recovery methods
        "method_recycle_bin": "Recycle Bin",
        "method_active_fs": "Directory Entry",
        "method_ntfs": "NTFS Deleted MFT",
        "method_ntfs_index": "NTFS Folder Index",
        "method_fat32": "FAT32 Directory",
        "method_exfat": "exFAT Directory",
        "method_carved": "Deep Content Carve",
        "method_unknown": "Drive Scan",
        # Recovery statuses & integrity labels
        "status_fully_recovered": "Fully Recovered",
        "status_partially_recovered": "Partially Recovered",
        "status_invalid": "Invalid",
        "integrity_intact": "Intact ({score}%)",
        "integrity_partial": "Partial ({score}%)",
        "integrity_damaged": "Damaged ({score}%)",
        # Validation plain-language explanations
        "val_ooxml_valid": "Document structure and contents are complete and readable.",
        "val_ooxml_partial": "Some parts of the document are readable, but part of the file was damaged or overwritten.",
        "val_ooxml_invalid": "File data appears overwritten or corrupted and cannot be opened.",
        "val_excel_valid": "Excel workbook verified ({sheets} sheet(s), {cells} cell(s), {formulas} formula(s)).",
        "val_excel_partial": "Excel workbook partially readable ({sheets} sheet(s), {cells} cell(s)), but some parts are damaged.",
        "val_csv_valid": "CSV table verified ({rows} row(s), {cols} column(s)).",
        "val_csv_invalid": "CSV data appears corrupted or unreadable.",
        "val_no_content": "Matching filename found in filesystem records, but its file data is missing, zeroed, or overwritten.",
        "preview_unavailable_no_content": "The matching filename was found in filesystem metadata, but its file data is no longer available on disk (for example, cleared by SSD TRIM or overwritten).",
        "val_pdf_valid": "PDF structure verified ({pages} page(s) readable).",
        "val_pdf_valid_encrypted": "Password-protected PDF structure verified and intact.",
        "val_pdf_partial": "PDF header found with partial content, but the file is incomplete or truncated.",
        "val_pdf_invalid": "PDF data appears overwritten or unreadable.",
        "val_ole_valid": "Office document structure verified and intact.",
        "val_ole_partial": "Document header found, but part of the file appears incomplete.",
        "val_ole_invalid": "Document data is damaged or overwritten and cannot be opened.",
        "val_empty": "File contains no readable data (all zeros or empty).",
        "val_unreadable": "Could not read file data from drive.",
        # Preview Dialog
        "preview_title": "Document Preview",
        "preview_loading": "Loading preview...",
        "preview_page_of": "Page {current} of {total}",
        "preview_prev_page": "Previous Page",
        "preview_next_page": "Next Page",
        "preview_sheet_label": "Sheet:",
        "preview_slide_title": "Slide {num}",
        "preview_encrypted_pdf": "This PDF is password-protected. Its structure is intact and it can be recovered, then opened with your password.",
        "preview_unavailable_invalid": "Preview is not available because this file's data was overwritten or damaged on the drive.",
        "preview_unavailable_generic": "Preview could not be rendered for this file, though its data can still be saved if needed.",
        "preview_truncated_notice": "Showing a preview of the beginning of this document. Recover the file to view everything.",
        "preview_select_checkbox": "Select this file for recovery",
        "preview_btn_close": "Close",
        "preview_meta_type": "Type",
        "preview_meta_size": "Size",
        "preview_meta_status": "Status",
        "preview_meta_integrity": "Integrity",
        "preview_meta_location": "Original Location",
        # Step 5 — Recover Files View
        "recover_title": "Recover Selected Files",
        "recover_subtitle": "Choose a safe folder on another drive to save your recovered documents.",
        "recover_summary_card": "{count} file(s) ready to recover • Total size: {size}",
        "recover_invalid_selected_note": (
            "Note: {count} of your selected file(s) are marked Invalid and may not open after recovery."
        ),
        "recover_dest_label": "Destination Folder",
        "recover_dest_placeholder": "Click 'Choose Folder...' to select where to save recovered files",
        "recover_btn_browse": "Choose Folder...",
        "recover_quick_drives_label": "Recommended safe drives (different physical drive):",
        "recover_same_drive_title": "Blocked: Same Physical Drive Detected!",
        "recover_same_drive_body": (
            "The selected folder is on the same physical drive as {source}. "
            "To protect your deleted data from permanent overwriting, saving onto the source physical drive is blocked. "
            "Please choose a folder on a different physical drive (such as another disk or a USB flash drive)."
        ),
        "recover_conflict_title": "Existing File(s) Found in Destination",
        "recover_conflict_body": (
            "{count} file(s) with the same name already exist in the destination folder.\n\n"
            "• Keep Both (Recommended): Saves recovered files with a new numbered name so nothing is overwritten.\n"
            "• Overwrite Existing: Replaces the existing files in the destination folder."
        ),
        "btn_keep_both": "Keep Both (Recommended)",
        "btn_overwrite_existing": "Overwrite Existing",
        "err_no_content": "No recoverable file data exists for this metadata-only record.",
        "recover_low_space_title": "Not Enough Free Space",
        "recover_low_space_body": (
            "The destination drive only has {free} available, but {needed} is needed. "
            "Please choose another folder with more free space."
        ),
        "recover_not_writable_title": "Cannot Write to This Folder",
        "recover_not_writable_body": (
            "The selected folder cannot be written to. Please choose another folder such as your Documents folder on a different drive."
        ),
        "recover_safe_banner": "Safe destination selected ({free} available on a different physical drive).",
        "recover_same_drive_confirm_title": "Save to Same Physical Drive?",
        "recover_same_drive_confirm_body": (
            "You selected a folder on the same physical drive as {source}.\n\n"
            "Writing files here may overwrite other deleted documents permanently. "
            "Are you sure you want to continue anyway?"
        ),
        "btn_choose_different_folder": "Choose Different Folder",
        "btn_continue_anyway": "Continue Anyway",
        "btn_start_recovery": "Start Recovery",
        "btn_back_to_results": "Back to Results",
        "recover_progress_title": "Recovering Your Files...",
        "recover_progress_item": "Saving {current} of {total}: {filename}",
        "btn_cancel_recovery": "Cancel",
        # Recovery complete report
        "report_title_success": "Recovery Complete!",
        "report_title_partial": "Recovery Finished with Some Issues",
        "report_title_cancelled": "Recovery Cancelled",
        "report_summary": "{succeeded} of {total} file(s) saved to {dest}",
        "report_stat_saved": "Saved Successfully",
        "report_stat_failed": "Could Not Save",
        "report_col_file": "File",
        "report_col_result": "Result",
        "report_col_saved_path": "Saved Location",
        "report_ok": "Saved",
        "report_failed": "Failed",
        "btn_open_folder": "Open Recovery Folder",
        # Advanced Dialog (optional)
        "adv_title": "Advanced Settings (Optional)",
        "adv_subtitle": "These settings are optional and are not needed for normal document recovery.",
        "adv_scan_mode_group": "Scan Behavior",
        "adv_deep_scan_cb": "Always include Deep Drive Scan (slower, useful for formatted drives)",
        "adv_include_invalid_cb": "Show invalid / overwritten files in scan results",
        "adv_max_size_label": "Maximum carved document size (MB):",
        "adv_image_group": "Disk Image Source (Optional)",
        "adv_image_desc": "Load a raw disk image file (.img, .raw, .dd) for recovery or testing.",
        "adv_btn_open_image": "Select Disk Image...",
        "adv_admin_group": "Windows Drive Access Permission",
        "adv_admin_yes": "Running with Administrator permission (full drive scanning enabled).",
        "adv_admin_no": "Running with standard user permission (Recycle Bin only unless elevated).",
        "adv_btn_elevate": "Restart as Administrator",
        "btn_save": "Save",
        "btn_close": "Close",
        # Helpful errors
        "err_title": "Notice",
        "err_drive_access_denied": (
            "Windows blocked direct access to {drive}. Click 'Enable Full Drive Scan' to grant Administrator permission."
        ),
        "err_drive_disconnected": "The drive {drive} is no longer accessible. Please check the connection and try again.",
        "err_folder_dialog_title": "Choose Destination Folder for Recovered Files",
        "err_dest_unwritable": "Could not save files to this folder. Please pick another folder.",
        "err_source_read": "Could not read original data from the source drive.",
        "err_disk_full": "The destination drive ran out of free space.",
        "err_generic": "Something went wrong: {detail}",
        "bytes_unit_b": "B",
        "bytes_unit_kb": "KB",
        "bytes_unit_mb": "MB",
        "bytes_unit_gb": "GB",
        "bytes_unit_tb": "TB",
        # Automatic Update System
        "update_banner_text": "A new version of DocRecover (v{version}) is available!",
        "update_btn_now": "Update Now",
        "update_btn_later": "Later",
        "update_dialog_title": "Software Update",
        "update_new_version_heading": "New Version Available: v{latest}",
        "update_version_compare": "Current version: v{current}  →  New version: v{latest}",
        "update_notes_label": "What's New",
        "update_notes_empty": "Improvements, stability fixes, and updates.",
        "update_size_label": "Download size: {size}",
        "update_btn_install": "Download & Install Update",
        "update_btn_open_release": "Open Download Page",
        "update_btn_skip": "Skip This Version",
        "update_checking": "Checking for updates...",
        "update_up_to_date_title": "Up to Date",
        "update_up_to_date_body": "You are already using the latest version of DocRecover (v{version}).",
        "update_downloading": "Downloading update... {done} / {total} ({pct}%)",
        "update_downloading_unknown": "Downloading update... {done}",
        "update_verifying": "Verifying update integrity...",
        "update_installing": "Installing update and restarting DocRecover...",
        "update_busy_warning": "Please wait until the current scan or recovery finishes before installing an update.",
        "update_err_network": "Could not check for updates right now. Please check your internet connection.",
        "update_err_config": "Automatic update repository is not configured.",
        "update_err_download": "Could not download or verify the update: {detail}",
        "adv_updates_group": "Automatic Updates",
        "adv_auto_updates_cb": "Automatically check for updates when the app starts",
        "adv_current_version": "Current version: v{version}",
        "adv_btn_check_updates": "Check for Updates Now",
    },
    "ar": {
        # App chrome
        "app_title": "DocRecover — استعادة المستندات",
        "app_name": "DocRecover",
        "app_subtitle": "استعادة المستندات بسهولة",
        "lang_switch_label": "English",
        "lang_tooltip": "التبديل إلى اللغة الإنجليزية",
        "theme_light": "فاتح",
        "theme_dark": "داكن",
        "theme_tooltip_to_dark": "التبديل إلى المظهر الداكن",
        "theme_tooltip_to_light": "التبديل إلى المظهر الفاتح",
        "btn_advanced": "إعدادات متقدمة",
        "btn_advanced_tooltip": "إعدادات متقدمة اختيارية (غير مطلوبة للاستخدام العادي)",
        "admin_badge_active": "صلاحية الفحص الكامل",
        "admin_badge_limited": "تفعيل الفحص الكامل",
        "admin_badge_limited_tooltip": "انقر لمنح صلاحية فحص الملفات المحذوفة نهائياً من القرص",
        # 5-Step navigation
        "step_1": "١. اختيار القرص",
        "step_2": "٢. أنواع الملفات",
        "step_3": "٣. الفحص",
        "step_4": "٤. النتائج",
        "step_5": "٥. الاستعادة",
        # Home View
        "home_heading": "استعادة المستندات المحذوفة",
        "home_subheading": "اختر القرص، وحدد أنواع المستندات، ثم ابدأ الفحص بسهولة دون أي خطوات تقنية.",
        "step1_title": "الخطوة ١ — اختيار القرص",
        "step1_subtitle": "انقر على القرص الذي كانت عليه ملفاتك المحذوفة.",
        "btn_refresh_drives": "تحديث الأقراص",
        "no_drives_found": "لم يتم العثور على أقراص متاحة. قم بتوصيل قرص ثم انقر على تحديث.",
        "drive_default_name": "قرص محلي",
        "drive_removable_name": "قرص قابل للإزالة",
        "drive_image_name": "صورة قرص",
        "drive_capacity_label": "السعة الكلية: {total}",
        "drive_available_label": "المساحة المتاحة: {free}",
        "drive_system_badge": "النظام",
        "drive_selected_badge": "محدد",
        # Drive media types
        "media_nvme_ssd": "قرص NVMe SSD",
        "media_ssd": "قرص SSD",
        "media_hdd": "قرص صلب (HDD)",
        "media_usb_flash": "ذاكرة فلاش USB",
        "media_external_drive": "قرص خارجي",
        "media_optical": "محرك أقراص ضوئية",
        "media_network": "قرص شبكة",
        "media_virtual": "قرص افتراضي",
        "media_unknown": "قرص تخزين",
        # Step 2 — File Types
        "step2_title": "الخطوة ٢ — اختيار أنواع الملفات",
        "step2_subtitle": "حدد أنواع المستندات التي ترغب في البحث عنها.",
        "type_word": "Word (وورد)",
        "type_word_desc": ".docx, .doc",
        "type_excel": "Excel (إكسل)",
        "type_excel_desc": ".xlsx, .xls, .xlsm, .csv",
        "type_pdf": "PDF",
        "type_pdf_desc": ".pdf",
        "type_powerpoint": "PowerPoint (باوربوينت)",
        "type_powerpoint_desc": ".pptx, .ppt",
        "type_all_docs": "جميع المستندات المدعومة",
        "type_all_docs_desc": "Word و Excel و PDF و PowerPoint",
        # Step 3 CTA
        "btn_start_scan": "بدء الفحص",
        "btn_start_search": "بحث",
        "filename_search_title": "البحث باسم ملف محدد (اختياري)",
        "filename_search_placeholder": "أدخل اسم الملف الكامل أو الجزئي (مثال: sales and paymend 2026)...",
        "filename_search_hint": "غير حساس لحالة الأحرف مع الحفاظ التام على التهجئة الأصلية دون تصحيح تلقائي. اتركه فارغاً لفحص جميع المستندات.",
        "ssd_trim_warning_title": "تنبيه قرص SSD / NVMe (قيود خاصية TRIM)",
        "ssd_trim_warning_body": (
            "هذا القرص من نوع SSD. على أقراص SSD قد تقوم خاصية TRIM في ويندوز بمسح بيانات الملفات المحذوفة نهائياً بعد الحذف بفترة قصيرة. "
            "قد يظل اسم الملف ظاهراً في سجلات القرص حتى إذا لم يعد محتواه قابلاً للاستعادة."
        ),
        "btn_view_last_results": "عرض النتائج ({count})",
        "home_hint_select_drive": "اختر قرصاً من الأعلى للبدء.",
        "home_hint_select_type": "اختر نوع ملف واحد على الأقل.",
        "home_hint_ready": "جاهز لفحص {drive} بحثاً عن {types}.",
        "home_hint_ready_query": "جاهز للبحث في {drive} عن «{query}» ({types}).",
        # Admin elevation friendly prompt
        "admin_prompt_title": "السماح بالفحص الكامل للقرص؟",
        "admin_prompt_body": (
            "للبحث عن الملفات المحذوفة نهائياً من {drive}، يحتاج ويندوز إلى صلاحية المسؤول.\n\n"
            "• منح الصلاحية (موصى به): يفحص سلة المحذوفات والملفات المحذوفة نهائياً من القرص.\n"
            "• فحص سريع فقط: يفحص سلة المحذوفات فقط دون الحاجة لصلاحية المسؤول."
        ),
        "admin_prompt_grant": "منح الصلاحية (موصى به)",
        "admin_prompt_quick": "فحص سريع فقط",
        "admin_prompt_cancel": "إلغاء",
        "admin_elevation_declined": "لم يتم منح صلاحية المسؤول. يمكنك متابعة الفحص السريع أو المحاولة مرة أخرى لاحقاً.",
        # Scan View (Step 3)
        "scan_title": "جارٍ فحص {drive}",
        "scan_subtitle": "يتم البحث عن مستنداتك المحذوفة بوضع القراءة فقط دون أي تعديل على القرص.",
        "scan_elapsed": "الوقت المنقضي",
        "scan_found": "الملفات المكتشفة",
        "scan_stage_label": "مرحلة الفحص الحالية",
        "scan_progress_preparing": "جارٍ فحص حجم القرص...",
        "scan_progress_percent": "اكتمل {pct}%",
        "btn_cancel_scan": "إلغاء الفحص",
        "scan_cancelling": "جارٍ إيقاف الفحص بأمان...",
        # Scan stages
        "stage_preparing": "تجهيز القراءة الآمنة للقرص...",
        "stage_recycle_bin": "فحص سلة المحذوفات...",
        "stage_active_search": "البحث في المجلدات المتاحة ومجلدات الحفظ التلقائي...",
        "stage_deleted_records": "فحص سجلات نظام الملفات وفهارس المجلدات...",
        "stage_validating": "التحقق من بنية الملفات وأوراق العمل وقابليتها للقراءة...",
        "stage_deep_carving": "البحث العميق في القرص عن محتوى المستندات القابلة للاستعادة...",
        "stage_finishing": "تنظيم النتائج المكتشفة...",
        # Scan completion notices
        "scan_cancelled_title": "تم إيقاف الفحص",
        "scan_cancelled_with_files": "تم إيقاف الفحص مبكراً. تم العثور على {count} ملف وهي جاهزة للمراجعة.",
        "scan_cancelled_no_files": "تم إلغاء الفحص قبل العثور على أي ملفات.",
        "scan_limited_banner": (
            "اكتمل الفحص السريع (سلة المحذوفات فقط). للبحث عن الملفات المحذوفة نهائياً، انقر على «تفعيل الفحص الكامل» في الأعلى."
        ),
        # Results View (Step 4)
        "results_title": "نتائج الفحص",
        "results_subtitle": "تم العثور على {count} مستند في {drive}",
        "results_subtitle_query": "تم العثور على {count} نتيجة في {drive} للبحث عن «{query}»",
        "results_empty_title": "لم يتم العثور على مستندات محذوفة",
        "results_empty_subtitle": (
            "لم يتم العثور على مستندات محذوفة مطابقة في {drive}. "
            "يمكنك تجربة «الفحص العميق» للبحث بشكل أوسع أو اختيار قرص آخر."
        ),
        "results_filter_empty": "لا توجد ملفات تطابق البحث أو عوامل التصفية الحالية.",
        "stat_total": "إجمالي النتائج",
        "stat_fully": "مستعاد بالكامل",
        "stat_partial": "مستعاد جزئياً",
        "stat_invalid": "غير صالح",
        "search_placeholder": "ابحث باسم الملف أو المجلد...",
        "filter_type_all": "جميع أنواع الملفات",
        "filter_status_all": "جميع الحالات",
        "btn_select_all_valid": "تحديد جميع الملفات الصالحة",
        "btn_clear_selection": "إلغاء التحديد",
        "btn_preview": "معاينة",
        "btn_deep_scan": "تشغيل الفحص العميق",
        "btn_deep_scan_tooltip": "البحث العميق عن المستندات التي أُزيلت سجلاتها من القرص",
        "btn_new_scan": "فحص جديد",
        "btn_recover_selected": "استعادة الملفات المحددة",
        "selection_summary": "تم تحديد {count} ملف ({size})",
        "selection_summary_none": "حدد الملفات باستخدام مربعات الاختيار لاستعادتها",
        # Table headers
        "col_select": "",
        "col_filename": "اسم الملف",
        "col_ext": "الامتداد",
        "col_type": "نوع الملف",
        "col_size": "الحجم",
        "col_method": "طريقة الاستعادة",
        "col_status": "حالة الاستعادة",
        "col_integrity": "السلامة",
        "col_confidence": "مستوى الثقة",
        "col_location": "المسار الأصلي",
        "col_actions": "معاينة",
        "location_unknown": "المجلد الأصلي غير معروف",
        "filename_unknown_hint": "(الاسم الأصلي غير معروف)",
        "preview_unavailable_btn": "غير متاحة",
        # 5 Match classifications
        "match_exact_name_and_content": "الاسم والمحتوى مستعادان",
        "match_matching_name_no_content": "الاسم موجود (بلا محتوى)",
        "match_content_unknown_name": "محتوى فقط (بلا اسم)",
        "match_partial_recovery": "استعادة جزئية",
        "match_invalid_or_corrupted": "ملف تالف أو غير صالح",
        # Confidence levels
        "conf_high": "عالية",
        "conf_medium": "متوسطة",
        "conf_low": "منخفضة",
        "conf_metadata_only": "الاسم فقط",
        "conf_none": "لا توجد",
        # Recovery methods
        "method_recycle_bin": "سلة المحذوفات",
        "method_active_fs": "سجل مجلد حالي",
        "method_ntfs": "سجل NTFS محذوف",
        "method_ntfs_index": "فهرس مجلد NTFS",
        "method_fat32": "سجل FAT32",
        "method_exfat": "سجل exFAT",
        "method_carved": "استخراج عميق للمحتوى",
        "method_unknown": "فحص القرص",
        # Statuses & integrity
        "status_fully_recovered": "مستعاد بالكامل",
        "status_partially_recovered": "مستعاد جزئياً",
        "status_invalid": "غير صالح",
        "integrity_intact": "سليم ({score}%)",
        "integrity_partial": "جزئي ({score}%)",
        "integrity_damaged": "تالف ({score}%)",
        # Validation explanations
        "val_ooxml_valid": "بنية المستند ومحتواه سليمان وقابلان للقراءة بالكامل.",
        "val_ooxml_partial": "بعض أجزاء المستند قابلة للقراءة، لكن جزءاً منه تالف أو تم الكتابة فوقه.",
        "val_ooxml_invalid": "يبدو أن بيانات الملف تالفة أو تم الكتابة فوقها ولا يمكن فتحه.",
        "val_excel_valid": "تم التحقق من مصنف Excel ({sheets} ورقة، {cells} خلية، {formulas} معادلة).",
        "val_excel_partial": "مصنف Excel قابل للقراءة جزئياً ({sheets} ورقة، {cells} خلية)، لكن بعض أجزائه تالفة.",
        "val_csv_valid": "تم التحقق من جدول CSV ({rows} صف، {cols} عمود).",
        "val_csv_invalid": "يبدو أن بيانات CSV تالفة أو غير قابلة للقراءة.",
        "val_no_content": "تم العثور على اسم الملف المطابق في سجلات القرص، لكن بياناته مفقودة أو تم مسحها أو الكتابة فوقها.",
        "preview_unavailable_no_content": "تم العثور على اسم الملف المطابق في بيانات النظام، لكن بيانات الملف لم تعد موجودة على القرص (بسبب TRIM على SSD أو الكتابة فوقها).",
        "val_pdf_valid": "تم التحقق من سلامة ملف PDF ({pages} صفحة قابلة للقراءة).",
        "val_pdf_valid_encrypted": "تم التحقق من سلامة ملف PDF المحمي بكلمة مرور وهو سليم.",
        "val_pdf_partial": "تم العثور على بداية ملف PDF ومحتوى جزئي، لكن الملف غير مكتمل.",
        "val_pdf_invalid": "يبدو أن بيانات ملف PDF تالفة أو تم الكتابة فوقها ولا يمكن قراءته.",
        "val_ole_valid": "تم التحقق من بنية مستند أوفيس وهو سليم.",
        "val_ole_partial": "تم العثور على ترويسة المستند، لكن جزءاً من البيانات غير مكتمل.",
        "val_ole_invalid": "بيانات المستند تالفة أو تم الكتابة فوقها ولا يمكن فتحه.",
        "val_empty": "الملف فارغ أو لا يحتوي على بيانات قابلة للقراءة.",
        "val_unreadable": "تعذرت قراءة بيانات الملف من القرص.",
        # Preview Dialog
        "preview_title": "معاينة المستند",
        "preview_loading": "جارٍ تحميل المعاينة...",
        "preview_page_of": "صفحة {current} من {total}",
        "preview_prev_page": "الصفحة السابقة",
        "preview_next_page": "الصفحة التالية",
        "preview_sheet_label": "الورقة:",
        "preview_slide_title": "الشريحة {num}",
        "preview_encrypted_pdf": "هذا الملف محمي بكلمة مرور. بنيته سليمة ويمكن استعادته ثم فتحه باستخدام كلمة المرور.",
        "preview_unavailable_invalid": "المعاينة غير متاحة لأن بيانات هذا الملف تالفة أو تم الكتابة فوقها على القرص.",
        "preview_unavailable_generic": "تعذر عرض معاينة لهذا الملف، لكن يمكنك حفظه إذا أردت.",
        "preview_truncated_notice": "يتم عرض معاينة لبداية المستند فقط. استعد الملف لعرضه بالكامل.",
        "preview_select_checkbox": "تحديد هذا الملف للاستعادة",
        "preview_btn_close": "إغلاق",
        "preview_meta_type": "النوع",
        "preview_meta_size": "الحجم",
        "preview_meta_status": "الحالة",
        "preview_meta_integrity": "السلامة",
        "preview_meta_location": "الموقع الأصلي",
        # Step 5 — Recover Files View
        "recover_title": "استعادة الملفات المحددة",
        "recover_subtitle": "اختر مجلداً آمناً على قرص آخر لحفظ المستندات المستعادة.",
        "recover_summary_card": "{count} ملف جاهز للاستعادة • الحجم الإجمالي: {size}",
        "recover_invalid_selected_note": (
            "ملاحظة: هناك {count} ملف محدد بحالة «غير صالح» وقد لا يفتح بعد الاستعادة."
        ),
        "recover_dest_label": "مجلد الحفظ (الوجهة)",
        "recover_dest_placeholder": "انقر على «اختيار مجلد...» لتحديد مكان حفظ الملفات المستعادة",
        "recover_btn_browse": "اختيار مجلد...",
        "recover_quick_drives_label": "أقراص آمنة موصى بها (قرص فعلي مختلف):",
        "recover_same_drive_title": "ممنوع: نفس القرص الفعلي!",
        "recover_same_drive_body": (
            "المجلد المختار يقع على نفس القرص الفعلي للقرص المصدر {source}. "
            "لحماية بياناتك المحذوفة من التلف الدائم، تم منع الحفظ على القرص المصدر. "
            "يُرجى اختيار مجلد على قرص فعلي آخر (مثل قرص مختلف أو ذاكرة USB)."
        ),
        "recover_conflict_title": "توجد ملفات بنفس الاسم في مجلد الوجهة",
        "recover_conflict_body": (
            "يوجد بالفعل {count} ملف بنفس الاسم داخل مجلد الحفظ.\n\n"
            "• الاحتفاظ بالاثنين (موصى به): يحفظ الملفات المستعادة باسم مرقّم جديد دون استبدال أي ملف حالي.\n"
            "• استبدال الملفات الحالية: يستبدل الملفات الموجودة في مجلد الوجهة."
        ),
        "btn_keep_both": "الاحتفاظ بالاثنين (موصى به)",
        "btn_overwrite_existing": "استبدال الملفات الحالية",
        "err_no_content": "لا توجد بيانات قابلة للاستعادة لهذا السجل (تم العثور على الاسم فقط).",
        "recover_low_space_title": "مساحة حرة غير كافية",
        "recover_low_space_body": (
            "القرص الوجهة يحتوي على {free} متاحة فقط، بينما المطلوب {needed}. "
            "يُرجى اختيار مجلد على قرص به مساحة أكبر."
        ),
        "recover_not_writable_title": "لا يمكن الحفظ في هذا المجلد",
        "recover_not_writable_body": (
            "لا توجد صلاحية للكتابة في هذا المجلد. يُرجى اختيار مجلد آخر على قرص مختلف."
        ),
        "recover_safe_banner": "وجهة آمنة محددة (تتوفر مساحة {free} على قرص فعلي مختلف).",
        "recover_same_drive_confirm_title": "الحفظ على نفس القرص الفعلي؟",
        "recover_same_drive_confirm_body": (
            "لقد اخترت مجلداً على نفس القرص الفعلي للقرص {source}.\n\n"
            "قد يؤدي الحفظ هنا إلى الكتابة فوق ملفات محذوفة أخرى بشكل دائم. "
            "هل تريد المتابعة على أي حال؟"
        ),
        "btn_choose_different_folder": "اختيار مجلد مختلف",
        "btn_continue_anyway": "المتابعة على أي حال",
        "btn_start_recovery": "بدء الاستعادة",
        "btn_back_to_results": "العودة إلى النتائج",
        "recover_progress_title": "جارٍ استعادة ملفاتك...",
        "recover_progress_item": "جارٍ حفظ {current} من {total}: {filename}",
        "btn_cancel_recovery": "إلغاء",
        # Recovery report
        "report_title_success": "تمت الاستعادة بنجاح!",
        "report_title_partial": "اكتملت الاستعادة مع بعض الملاحظات",
        "report_title_cancelled": "تم إلغاء الاستعادة",
        "report_summary": "تم حفظ {succeeded} من أصل {total} ملف في {dest}",
        "report_stat_saved": "تم الحفظ بنجاح",
        "report_stat_failed": "تعذر الحفظ",
        "report_col_file": "الملف",
        "report_col_result": "النتيجة",
        "report_col_saved_path": "مكان الحفظ",
        "report_ok": "تم الحفظ",
        "report_failed": "فشل",
        "btn_open_folder": "فتح مجلد الاستعادة",
        # Advanced Dialog
        "adv_title": "إعدادات متقدمة (اختيارية)",
        "adv_subtitle": "هذه الإعدادات اختيارية ولا تحتاجها للاستخدام اليومي لاستعادة المستندات.",
        "adv_scan_mode_group": "خيارات الفحص",
        "adv_deep_scan_cb": "تضمين الفحص العميق للقرص دائماً (أبطأ، مفيد للأقراص المهيأة)",
        "adv_include_invalid_cb": "إظهار الملفات غير الصالحة / التالفة في النتائج",
        "adv_max_size_label": "الحد الأقصى لحجم المستند في الفحص العميق (ميجابايت):",
        "adv_image_group": "فحص ملف صورة قرص (اختياري)",
        "adv_image_desc": "افتح ملف صورة قرص (.img, .raw, .dd) للاستعادة أو الاختبار.",
        "adv_btn_open_image": "اختيار صورة قرص...",
        "adv_admin_group": "صلاحية الوصول إلى الأقراص في ويندوز",
        "adv_admin_yes": "يعمل التطبيق بصلاحية المسؤول (الفحص الكامل للأقراص مفعّل).",
        "adv_admin_no": "يعمل التطبيق بصلاحية مستخدم عادي (سلة المحذوفات فقط ما لم يتم منح الصلاحية).",
        "adv_btn_elevate": "إعادة التشغيل كمسؤول",
        "btn_save": "حفظ",
        "btn_close": "إغلاق",
        # Helpful errors
        "err_title": "تنبيه",
        "err_drive_access_denied": (
            "منع ويندوز الوصول المباشر إلى {drive}. انقر على «تفعيل الفحص الكامل» لمنح صلاحية المسؤول."
        ),
        "err_drive_disconnected": "لم يعد بالإمكان الوصول إلى القرص {drive}. يُرجى التحقق من التوصيل والمحاولة مرة أخرى.",
        "err_folder_dialog_title": "اختر مجلد الحفظ للملفات المستعادة",
        "err_dest_unwritable": "تعذر حفظ الملفات في هذا المجلد. يُرجى اختيار مجلد آخر.",
        "err_source_read": "تعذرت قراءة البيانات الأصلية من القرص المصدر.",
        "err_disk_full": "انتهت المساحة الحرة على القرص الوجهة.",
        "err_generic": "حدث خطأ غير متوقع: {detail}",
        "bytes_unit_b": "بايت",
        "bytes_unit_kb": "ك.ب",
        "bytes_unit_mb": "م.ب",
        "bytes_unit_gb": "ج.ب",
        "bytes_unit_tb": "ت.ب",
        # Automatic Update System
        "update_banner_text": "يتوفر إصدار جديد من DocRecover (v{version})!",
        "update_btn_now": "تحديث الآن",
        "update_btn_later": "لاحقاً",
        "update_dialog_title": "تحديث البرنامج",
        "update_new_version_heading": "يتوفر إصدار جديد: v{latest}",
        "update_version_compare": "الإصدار الحالي: v{current}  ←  الإصدار الجديد: v{latest}",
        "update_notes_label": "ما الجديد في هذا الإصدار",
        "update_notes_empty": "تحسينات عامة وإصلاحات لاستقرار البرنامج.",
        "update_size_label": "حجم التحديث: {size}",
        "update_btn_install": "تنزيل وتثبيت التحديث",
        "update_btn_open_release": "فتح صفحة التنزيل",
        "update_btn_skip": "تجاهل هذا الإصدار",
        "update_checking": "جارٍ البحث عن تحديثات...",
        "update_up_to_date_title": "البرنامج محدّث",
        "update_up_to_date_body": "أنت تستخدم بالفعل أحدث إصدار من DocRecover (v{version}).",
        "update_downloading": "جارٍ تنزيل التحديث... {done} / {total} ({pct}%)",
        "update_downloading_unknown": "جارٍ تنزيل التحديث... {done}",
        "update_verifying": "جارٍ التحقق من سلامة ملف التحديث...",
        "update_installing": "جارٍ تثبيت التحديث وإعادة تشغيل البرنامج...",
        "update_busy_warning": "يُرجى الانتظار حتى ينتهي الفحص أو الاستعادة الحالية قبل تثبيت التحديث.",
        "update_err_network": "تعذر التحقق من التحديثات حالياً. يُرجى التأكد من اتصالك بالإنترنت.",
        "update_err_config": "لم يتم ضبط مستودع التحديثات التلقائية.",
        "update_err_download": "تعذر تنزيل التحديث أو التحقق من سلامته: {detail}",
        "adv_updates_group": "التحديثات التلقائية",
        "adv_auto_updates_cb": "التحقق تلقائياً من وجود تحديثات عند تشغيل البرنامج",
        "adv_current_version": "الإصدار الحالي: v{version}",
        "adv_btn_check_updates": "التحقق من التحديثات الآن",
    },
}


class Translator:
    """Stateful language translator supporting live EN <-> AR switching."""

    def __init__(self, lang: str = "en") -> None:
        self._lang = lang if lang in TRANSLATIONS else "en"

    @property
    def lang(self) -> str:
        return self._lang

    @property
    def is_rtl(self) -> bool:
        return self._lang == "ar"

    def set_lang(self, lang: str) -> None:
        if lang in TRANSLATIONS:
            self._lang = lang

    def t(self, key: str, **kwargs: Any) -> str:
        table = TRANSLATIONS.get(self._lang, TRANSLATIONS["en"])
        if key in table:
            template = table[key]
        elif key in TRANSLATIONS["en"]:
            template = TRANSLATIONS["en"][key]
        else:
            template = key
        if kwargs:
            try:
                return template.format(**kwargs)
            except Exception:
                return template
        return template

    def format_bytes(self, num_bytes: int) -> str:
        size = float(max(0, num_bytes))
        units = (
            self.t("bytes_unit_b"),
            self.t("bytes_unit_kb"),
            self.t("bytes_unit_mb"),
            self.t("bytes_unit_gb"),
            self.t("bytes_unit_tb"),
        )
        idx = 0
        while size >= 1024.0 and idx < len(units) - 1:
            size /= 1024.0
            idx += 1
        if idx == 0:
            formatted = f"{int(size)} {units[idx]}"
        elif size >= 100:
            formatted = f"{size:.0f} {units[idx]}"
        else:
            formatted = f"{size:.1f} {units[idx]}"
        return formatted

    def format_duration(self, seconds: float) -> str:
        total = max(0, int(seconds))
        hours, rem = divmod(total, 3600)
        mins, secs = divmod(rem, 60)
        text = f"{hours:02d}:{mins:02d}:{secs:02d}" if hours else f"{mins:02d}:{secs:02d}"
        return ltr_isolate(text) if self.is_rtl else text
