# frozen_string_literal: true

# Saves the open model, or saves it under a new name, after copying the file on disk to a backup folder.
#
# Changes the file on disk; with "as", also the path the open document has. Run it only when the user asked to save.
# The backup is the file as last saved, copied before this save under its name and a timestamp, and its size is
# checked against the original. When the user has saved since the state wanted, the only older copy is the one
# ".skb" SketchUp keeps beside the file: copy that out before anything saves again. A model never saved has no file:
# give it "as", and it needs no backup.
#
# Reply: saved, the open model's path and "modified" after the save, the active scene, the backup's path, and the
# seconds the save took (13 s for a 570 MB model on SketchUp 2026.1 for Windows).
#
# args: {
#   "expect_model" => "house.skp",              # required: refuse unless the open model's path ends with this
#   "backup_folder" => "C:/Backups/house",      # required when the model has a file; keep it outside synced folders
#   "scene" => "Ground floor plan",             # optional: select this scene first, so the model opens on it
#   "as" => "C:/Projects/house/house v2.skp"    # optional: save under this new path, which must not exist
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
model = kit.model
kit.fetch(@args, 'expect_model')
source = model.path
target = @args['as']
raise ArgumentError, 'the model has never been saved: give "as" with a new path' if source.empty? && target.nil?

kit.expect_model(@args) unless source.empty?
kit.new_file(target) if target

backup = nil
unless source.empty?
  folder = kit.fetch(@args, 'backup_folder')
  stamp = Time.now.strftime('%Y%m%d-%H%M%S')
  backup = kit.new_file(File.join(folder, "#{File.basename(source, '.*')} #{stamp}#{File.extname(source)}"))
  File.open(backup, File::WRONLY | File::CREAT | File::EXCL | File::BINARY) do |copy|
    File.open(source, 'rb') { |original| IO.copy_stream(original, copy) }
  end
  unless File.size(backup) == File.size(source)
    raise "the backup #{backup} holds #{File.size(backup)} bytes and the model file #{File.size(source)}: nothing was saved"
  end
end

if @args['scene']
  page = model.pages.find { |candidate| candidate.name == @args['scene'] }
  raise ArgumentError, "no scene named #{@args['scene'].inspect}: nothing was saved" unless page

  kit.select_page(page)
end

started = Time.now
saved = target ? model.save(target) : model.save
raise "SketchUp did not save #{target || source}" unless saved

{
  saved: saved,
  path: model.path,
  modified: model.modified?,
  scene: model.pages.selected_page ? model.pages.selected_page.name : nil,
  backup: backup,
  seconds: (Time.now - started).round(1)
}
