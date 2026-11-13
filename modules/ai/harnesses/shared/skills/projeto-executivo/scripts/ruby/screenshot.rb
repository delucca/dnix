# frozen_string_literal: true

# Writes a PNG of the SketchUp view. With "scene", switches to that scene first and stays on it.
# args: { "path" => "C:/.../vista.png", "scene" => "PL 03 Layout", "width" => 1600 }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
model = kit.model
view = model.active_view
path = kit.new_file(kit.fetch(@args, 'path'))

if @args['scene']
  target = model.pages.find { |page| page.name == @args['scene'] }
  raise "no scene named #{@args['scene'].inspect}" unless target

  options = model.options['PageOptions']
  animated = options['ShowTransition']
  options['ShowTransition'] = false
  begin
    model.pages.selected_page = target
  ensure
    options['ShowTransition'] = animated
  end
end

width = (@args['width'] || 1600).to_i
height = (width * view.vpheight / view.vpwidth.to_f).round
raise "SketchUp could not write #{path}" unless view.write_image(filename: path, width: width, height: height, antialias: true)

{ path: path, width: width, height: height, scene: @args['scene'] }
