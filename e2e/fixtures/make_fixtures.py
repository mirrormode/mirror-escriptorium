"""Write the small files the import and export tests upload.

    python e2e/fixtures/make_fixtures.py   # in the app's image: Pillow, kraken

The output is committed; run this again only to change it. Two pages of
three lines of text each, as the seeded document's (see e2e_seed), and:

- folio1.png, folio2.png: the page images
- scan.pdf: the same two pages as a PDF
- folio1.alto.xml, folio1.page.xml: three transcribed lines on folio1.png,
  in ALTO 4 and PAGE 2013, with their schema location (the upload refuses
  a file without one)
- book.zip: a METS file, both images and an ALTO file per page
- tiny.mlmodel: a recognition model kraken loads and runs, untrained (its
  output is noise): enough to test the upload and the transcription task
"""
import io
import os
import zipfile

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))

WIDTH, HEIGHT = 1000, 600
LINE_X = (100, 900)
LINE_Y = (180, 300, 420)
TEXTS = {
    'folio1': ['Incipit liber primus', 'de natura rerum', 'capitulum primum'],
    'folio2': ['Explicit liber primus', 'incipit secundus', 'de caelo et mundo'],
}


def page(name):
    """The page's three lines of text, which a segmentation model finds."""
    image = Image.new('L', (WIDTH, HEIGHT), 235)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=48)
    for y, text in zip(LINE_Y, TEXTS[name]):
        draw.text((LINE_X[0], y), text, font=font, fill=20, anchor='ls')
    return image


def png(image):
    buffer = io.BytesIO()
    image.save(buffer, 'png', optimize=True)
    return buffer.getvalue()


def alto(name):
    lines = ''.join(f'''
        <TextLine ID="{name}_l{i}" HPOS="{LINE_X[0]}" VPOS="{y - 45}" WIDTH="{LINE_X[1] - LINE_X[0]}" HEIGHT="50">
          <String CONTENT="{text}" HPOS="{LINE_X[0]}" VPOS="{y - 45}" WIDTH="{LINE_X[1] - LINE_X[0]}" HEIGHT="50"/>
        </TextLine>''' for i, (y, text) in enumerate(zip(LINE_Y, TEXTS[name])))
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<alto xmlns="http://www.loc.gov/standards/alto/ns-v4#"
      xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
      xsi:schemaLocation="http://www.loc.gov/standards/alto/ns-v4# http://www.loc.gov/standards/alto/v4/alto-4-0.xsd">
  <Description>
    <MeasurementUnit>pixel</MeasurementUnit>
    <sourceImageInformation><fileName>{name}.png</fileName></sourceImageInformation>
  </Description>
  <Layout>
    <Page WIDTH="{WIDTH}" HEIGHT="{HEIGHT}" PHYSICAL_IMG_NR="0" ID="{name}_page">
      <PrintSpace HPOS="0" VPOS="0" WIDTH="{WIDTH}" HEIGHT="{HEIGHT}">
      <TextBlock ID="{name}_b" HPOS="80" VPOS="110" WIDTH="840" HEIGHT="340">{lines}
      </TextBlock>
      </PrintSpace>
    </Page>
  </Layout>
</alto>
'''


def pagexml(name):
    def points(*pts):
        return ' '.join(f'{x},{y}' for x, y in pts)
    lines = ''.join(f'''
      <TextLine id="{name}_l{i}">
        <Coords points="{points((LINE_X[0], y - 45), (LINE_X[1], y - 45), (LINE_X[1], y + 5), (LINE_X[0], y + 5))}"/>
        <Baseline points="{points((LINE_X[0], y), (LINE_X[1], y))}"/>
        <TextEquiv><Unicode>{text}</Unicode></TextEquiv>
      </TextLine>''' for i, (y, text) in enumerate(zip(LINE_Y, TEXTS[name])))
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<PcGts xmlns="http://schema.primaresearch.org/PAGE/gts/pagecontent/2013-07-15"
       xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
       xsi:schemaLocation="http://schema.primaresearch.org/PAGE/gts/pagecontent/2013-07-15 http://schema.primaresearch.org/PAGE/gts/pagecontent/2013-07-15/pagecontent.xsd">
  <Metadata><Creator>eScriptorium e2e fixtures</Creator><Created>2026-01-01T00:00:00</Created><LastChange>2026-01-01T00:00:00</LastChange></Metadata>
  <Page imageFilename="{name}.png" imageWidth="{WIDTH}" imageHeight="{HEIGHT}">
    <TextRegion id="{name}_r">
      <Coords points="{points((80, 110), (920, 110), (920, 450), (80, 450))}"/>{lines}
    </TextRegion>
  </Page>
</PcGts>
'''


METS = '''<?xml version="1.0" encoding="UTF-8"?>
<mets xmlns="http://www.loc.gov/METS/" xmlns:xlink="http://www.w3.org/1999/xlink">
  <fileSec>
    <fileGrp USE="image">
      <file ID="img1"><FLocat xlink:href="images/folio1.png"/></file>
      <file ID="img2"><FLocat xlink:href="images/folio2.png"/></file>
    </fileGrp>
    <fileGrp USE="transcript">
      <file ID="alto1"><FLocat xlink:href="alto/folio1.xml"/></file>
      <file ID="alto2"><FLocat xlink:href="alto/folio2.xml"/></file>
    </fileGrp>
  </fileSec>
  <structMap TYPE="physical">
    <div TYPE="book">
      <div TYPE="page"><fptr FILEID="img1"/><fptr FILEID="alto1"/></div>
      <div TYPE="page"><fptr FILEID="img2"/><fptr FILEID="alto2"/></div>
    </div>
  </structMap>
</mets>
'''


def tiny_model(path):
    import torch
    from kraken.lib import vgsl
    torch.manual_seed(0)
    model = vgsl.TorchVGSLModel(vgsl='[1,48,0,1 Cr3,3,8 Mp2,2 S1(1x0)1,3 Lbx16 O1c28]',
                                codec=list(' abcdefghijklmnopqrstuvwxyz'),
                                model_type=['recognition'], one_channel_mode='L')
    model.save_model(path)


def main():
    pages = {name: page(name) for name in TEXTS}

    def write(name, content):
        mode = 'wb' if isinstance(content, bytes) else 'w'
        with open(os.path.join(HERE, name), mode) as fh:
            fh.write(content)

    for name, image in pages.items():
        write(f'{name}.png', png(image))

    pdf = io.BytesIO()
    first, *rest = [image.convert('RGB') for image in pages.values()]
    first.save(pdf, 'PDF', save_all=True, append_images=rest, resolution=150)
    write('scan.pdf', pdf.getvalue())

    write('folio1.alto.xml', alto('folio1'))
    write('folio1.page.xml', pagexml('folio1'))

    book = io.BytesIO()
    with zipfile.ZipFile(book, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('mets.xml', METS)
        for name, image in pages.items():
            zf.writestr(f'images/{name}.png', png(image))
            zf.writestr(f'alto/{name}.xml', alto(name))
    write('book.zip', book.getvalue())

    tiny_model(os.path.join(HERE, 'tiny.mlmodel'))


if __name__ == '__main__':
    main()
