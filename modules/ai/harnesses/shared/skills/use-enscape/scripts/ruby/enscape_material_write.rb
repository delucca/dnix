# frozen_string_literal: true

# Writes one material's Enscape data after saving the original to a new backup file, in one undoable operation.
# Never saves the model. Refuses, before writing anything, text that does not parse as Enscape material XML and a
# backup path that is missing or already exists. The text is written with a leading byte order mark, as Enscape's own is.
# args: {
#   "material" => "Stone floor",                      # the material's name, as enscape_info lists it
#   "data" => "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<SketchupMaterial ...", # the new MaterialData text; or
#   "data_file" => "C:/Projects/house/enscape/stone-floor.xml",                   # a UTF-8 file that holds it
#   "backup" => "C:/Projects/house/backup/stone-floor-materialdata.json",         # a new file; receives the original
#   "expect_model" => "house.skp"                     # optional: do nothing unless the open model's path ends with this
# }

load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')
load File.join(File.dirname(__FILE__), 'enscape_kit.rb')

kit = SUBridge::Kit
enscape = SUBridge::EnscapeKit
model = kit.model
kit.expect_model(@args)

name = kit.fetch(@args, 'material')
material = model.materials[name]
raise "no material named #{name}: enscape_info lists the materials that carry Enscape data" unless material

backup = @args['backup']
if backup.nil? || backup.to_s.empty?
  raise ArgumentError, 'missing argument "backup": a new file that receives the original first. Nothing was written'
end
raise ArgumentError, 'give "data" or "data_file", not both' unless @args['data'].nil? ^ @args['data_file'].nil?

text = @args['data'] || File.read(@args['data_file'], encoding: 'UTF-8')
raise ArgumentError, '"data" must be a string. Nothing was written' unless text.is_a?(String)
raise 'the new text is not valid UTF-8. Nothing was written' unless text.valid_encoding?

_, error = enscape.parse(text, enscape::MATERIAL_ROOT)
raise "the new text is not Enscape material data: #{error}. Nothing was written" if error

bom_added = !text.start_with?(enscape::BOM)
text = enscape::BOM + text if bom_added

original = material.get_attribute(enscape::MATERIAL, enscape::MATERIAL_KEY)
kit.write_json(backup, { model: model.path, material: name, dictionary: enscape::MATERIAL,
                         key: enscape::MATERIAL_KEY, data: original })
kept = JSON.parse(File.read(backup, encoding: 'UTF-8'))
raise "the backup at #{backup} does not hold the original: nothing was written to the model" unless kept['data'] == original

kit.operation('Write Enscape material data') do
  material.set_attribute(enscape::MATERIAL, enscape::MATERIAL_KEY, text)
end

written = material.get_attribute(enscape::MATERIAL, enscape::MATERIAL_KEY)
_, error_after = enscape.parse(written, enscape::MATERIAL_ROOT)
still_failing = enscape.material_data(model).map do |other, other_text|
  other.name if enscape.parse(other_text, enscape::MATERIAL_ROOT)[1]
end
{
  material: name,
  bytes: written.bytesize,
  bom_added: bom_added,
  backup: backup,
  parses: error_after.nil?,
  still_failing: still_failing.compact,
  modified: model.modified?
}
