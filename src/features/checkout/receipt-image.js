// Leave room for the multipart envelope on Vercel's default 4.5 MB request limit.
const maxFileBytes = 4_000_000;
const maxPixels = 16_000_000;

export async function prepareReceipt(file) {
  if (!file?.size) throw new Error("Choose a PNG or JPEG receipt.");
  const bytes = new Uint8Array(await file.slice(0, 8).arrayBuffer());
  const png = [137, 80, 78, 71, 13, 10, 26, 10].every((v, i) => bytes[i] === v);
  const jpeg = bytes[0] === 255 && bytes[1] === 216 && bytes[2] === 255;
  if (!png && !jpeg) throw new Error("Choose a PNG or JPEG image. PDF and WebP receipts are unsupported.");
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    try { await image.decode(); } catch { throw new Error("This image could not be opened. Choose another PNG or JPEG."); }
    const pixels = image.naturalWidth * image.naturalHeight;
    if (png && pixels <= maxPixels && file.size <= maxFileBytes) return file;

    // Django re-encodes even JPEG inputs as RGB PNG. Measure that format here.
    let scale = Math.min(1, Math.sqrt(maxPixels / pixels));
    const canvas = document.createElement("canvas");
    do {
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "white";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.imageSmoothingQuality = "high";
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
      if (!blob) break;
      if (blob.size <= maxFileBytes) {
        if (jpeg && scale === 1 && file.size <= maxFileBytes) return file;
        return new File([blob], "receipt.png", { type: "image/png" });
      }
      scale *= Math.min(0.9, Math.sqrt(maxFileBytes / blob.size));
    } while (Math.max(image.naturalWidth, image.naturalHeight) * scale >= 1400);
    throw new Error("Crop extra background from the receipt and try again. Keep the amount and reference legible.");
  } finally { URL.revokeObjectURL(url); }
}
