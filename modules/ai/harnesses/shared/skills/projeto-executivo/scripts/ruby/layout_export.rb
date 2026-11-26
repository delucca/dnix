# frozen_string_literal: true

# Exports a LayOut document to PDF, to one PNG per page for review, or both. Never replaces a file.
# args: {
#   "layout" => "C:/.../projeto-executivo-R00.layout",
#   "pdf" => "C:/.../projeto-executivo-R00.pdf",   # optional
#   "png_folder" => "C:/.../conferencia/R00",      # optional; must exist and be empty
#   "pages" => "1,3-5",                            # optional; counts from 1
#   "quality" => "high",                           # low, medium or high
#   "dpi" => 110                                   # PNG only
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
path = kit.fetch(@args, 'layout')
raise "no LayOut document at #{path}" unless File.file?(path)
raise 'give "pdf", "png_folder" or both' unless @args['pdf'] || @args['png_folder']

qualities = {
  'low' => Layout::PageInfo::RESOLUTION_LOW,
  'medium' => Layout::PageInfo::RESOLUTION_MEDIUM,
  'high' => Layout::PageInfo::RESOLUTION_HIGH
}
document = Layout::Document.open(path)
quality = @args['quality'] || 'high'
document.page_info.output_resolution = qualities.fetch(quality) { raise "unknown quality #{quality.inspect}" }
options = {}
options[:page_range] = @args['pages'] if @args['pages']
result = { layout: path }

if @args['pdf']
  pdf = kit.new_file(@args['pdf'])
  document.export(pdf, options)
  result[:pdf] = pdf
end

if @args['png_folder']
  folder = @args['png_folder']
  raise "the folder #{folder} does not exist" unless File.directory?(folder)
  raise "the folder #{folder} is not empty" unless Dir.children(folder).empty?

  # Paper that is not printed exports as transparent, which most viewers show as black. The document on disk keeps its setting.
  document.page_info.print_paper_color = true
  document.export(File.join(folder, 'pagina.png'), options.merge(dpi: (@args['dpi'] || 110).to_i))
  result[:png] = Dir.children(folder).sort.map { |name| File.join(folder, name) }
end

result
