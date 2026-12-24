from PIL import Image, ImageDraw
img = Image.new("RGBA", (1024,1024))
d = ImageDraw.Draw(img)
d.rounded_rectangle((53,53,971,971), radius=195, fill="#10384b")
d.rounded_rectangle((175,305,849,773),radius=64,fill="#34c5ab")
d.rounded_rectangle((237,221,786,674),radius=44,fill="#f3fffd")
d.rounded_rectangle((308,305,719,340),radius=17,fill="#14675f")
d.rounded_rectangle((308,392,618,427),radius=17,fill="#14675f")
d.rounded_rectangle((175,505,849,796),radius=55,fill="#18a692")
for i,h in enumerate([20,53,86,42,66,34,14]):
    x=313+66*i
    d.rounded_rectangle((x-15,650-h,x+15,650+h),radius=14,fill="white")
img.save('build/Raadsmap.icns')
