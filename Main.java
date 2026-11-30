import java.util.*;
public class Main {
    public static void main(String[] args) {
        Scanner obj = new Scanner(System.in);
        int n = obj.nextInt();
        int i, j;
        for ( i = 0; i < n; i++) {
            for (j = 0;j<n;j++){
                if(i== 0 || i == n-1 || j == 0 || i==n/2) {
                    System.out.println("E");
                    }
                    else {
                        System.out.println(" ");
                    }
                }
                 System.out.println(" ");
            }
        }
    }

