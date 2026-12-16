
import pytesseract
from PIL import Image, ImageDraw, ImageFont

pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

image = Image.new("RGB", (1000, 200), "white")
draw = ImageDraw.Draw(image)
font = ImageFont.truetype("arialbd.ttf", 55)

draw.text(
    (30, 55),
    "RETURN SHIELD AI OCR TEST",
    fill="black",
    font=font
)

extracted_text = pytesseract.image_to_string(
    image,
    config="--oem 3 --psm 6"
)

print("\nOCR RESULT:")
print(extracted_text)

required_words = ["RETURN", "SHIELD", "OCR", "TEST"]
recognized = extracted_text.upper()

if all(word in recognized for word in required_words):
    print("\nSUCCESS: OCR EXTRACTION WORKING!")
    print("Note: AI character recognition should be checked separately.")
else:
    print("\nFAILED: SOME EXPECTED WORDS WERE NOT DETECTED.")
