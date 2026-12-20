# frozen_string_literal: true

# Exports a LayOut document to PDF, to one PNG per page, or both. Changes nothing: the document is not saved, and no file is replaced.
# args: {
#   "layout" => "C:/Projects/house/sheets/house-R01.layout",
#   "pdf" => "C:/Projects/house/sheets/house-R01.pdf",  # optional
#   "png_folder" => "C:/Projects/house/check/R01",     # optional; created when missing, refused when it holds files
#   "pages" => "1,3-5",                                # optional; counts from 1
#   "quality" => "high",                               # low, medium or high
#   "dpi" => 110                                       # PNG only
# }
# The reply lists the files written. A one-page PNG export is page.png; more pages are page_<n>_<page name>.png, with n
# padded to the digits of the page count.

load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')
load File.join(File.dirname(__FILE__), 'layout_kit.rb')

kit = SUBridge::Kit
lk = SUBridge::LayoutKit
path = kit.fetch(@args, 'layout')
raise "no LayOut document at #{path}" unless File.file?(path)

problems = lk.export_problems(@args)
raise "nothing was exported: #{problems.join('; ')}" unless problems.empty?

document = Layout::Document.open(path)
{ layout: path }.merge(lk.export(document, @args))
