package cdd_test_01.barCode;

import com.google.zxing.*;
import com.google.zxing.common.GlobalHistogramBinarizer;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.client.j2se.BufferedImageLuminanceSource;
import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.File;
import java.io.IOException;

/**
 * ÌõÂëÊ¶±ð
 */
public class BarcodeReaderZx {
    public static void main(String[] args) {
        try {
            File file = new File("E://TestImage/002.jpg");
            BufferedImage image = ImageIO.read(file);
            LuminanceSource source = new BufferedImageLuminanceSource(image);
            Binarizer binarizer = new HybridBinarizer(source);
            BinaryBitmap bitmap = new BinaryBitmap(binarizer);

            Result result = new MultiFormatReader().decode(bitmap);
            System.out.println("Barcode format: " + result.getBarcodeFormat());
            System.out.println("Barcode content: " + result.getText());
            if (result.getText().equals("90112071023000302000112250610234")) {
                System.out.println(true);
            }
        } catch (IOException | NotFoundException e) {
            e.printStackTrace();
        }
    }
}
