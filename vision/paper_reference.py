import cv2
import numpy as np

class PaperReference:
    """Recognize the printed sheet from matching details in known paper samples."""
    def __init__(self, folder):
        self.sift = cv2.SIFT_create(nfeatures=350, contrastThreshold=0.012)
        self.matcher = cv2.BFMatcher()
        self.refs = []
        for tag, rect in [('145015',(108,222,421,351)), ('145030',(175,97,438,349)), ('142723',(253,255,385,343))]:
            path = folder / ('muestra_20261130_' + tag + '.jpg')
            ref = cv2.imread(str(path))
            if ref is None:
                continue
            x,y,r,b = rect
            pts, desc = self.features(ref[y:b,x:r])
            if desc is not None:
                self.refs.append((pts, desc))

    def features(self, image):
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        mask = cv2.erode(cv2.inRange(gray,105,255),np.ones((7,7),np.uint8))
        k, d = self.sift.detectAndCompute(gray, mask)
        return np.float32([pt.pt for pt in k]).reshape(-1,2), d

    def locate(self, crop, changed):
        pts, desc = self.features(crop)
        if desc is None or len(desc)<8:
            return None
        for ref, rd in self.refs:
            pairs = self.matcher.knnMatch(rd,desc,k=2)
            good = sorted((a for a,b in pairs if a.distance < 0.72*b.distance),key=lambda m:m.distance)
            unique = {m.trainIdx:m for m in reversed(good)}
            good = list(unique.values())
            if len(good)<8:
                continue
            src = np.float32([ref[m.queryIdx] for m in good])
            dst = np.float32([pts[m.trainIdx] for m in good])
            mat, mask = cv2.estimateAffinePartial2D(src,dst,ransacReprojThreshold=3)
            if mat is None or mask.sum()<8 or mask.mean()<0.55:
                continue
            hit=dst[mask.ravel().astype(bool)]
            xx=np.clip((hit[:,0]*changed.shape[1]/crop.shape[1]).astype(int),0,changed.shape[1]-1)
            yy=np.clip((hit[:,1]*changed.shape[0]/crop.shape[0]).astype(int),0,changed.shape[0]-1)
            hit=hit[changed[yy,xx]>0]
            if len(hit)<8:
                continue
            x,y,w,h=cv2.boundingRect(hit)
            if w>=18 and h>=12 and cv2.contourArea(cv2.convexHull(hit))>=180:
                return x,y,x+w,y+h
        return None

